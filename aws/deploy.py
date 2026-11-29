#!/usr/bin/env python3
"""Deploy the weather dashboard renderer to AWS Lambda behind a public function URL.

The Kindle requests the URL (with a secret key) every 30 minutes, and the function
fetches the forecast and draws the PNG on the spot, so there's no schedule to miss.

Usage, from the repo root, with an AWS profile allowed by aws/deployer-policy.json:
    AWS_PROFILE=kindle-weather .venv/bin/python aws/deploy.py
To change the dashboard's settings, set any of LATITUDE, LONGITUDE, PLACE_NAME,
TIMEZONE, UNITS, CLOCK or ROTATE in the environment when running it (settings you
don't set are kept). Safe to re-run. `--destroy` removes everything it created.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parent.parent
FUNCTION = "kindle-weather"
ROLE = "kindle-weather-lambda"
REGION = os.environ.get("AWS_REGION") or "ap-southeast-2"
RUNTIME, PYTHON_VERSION = "python3.14", "3.14"
PILLOW = "pillow==13.0.0"
LOG_GROUP = f"/aws/lambda/{FUNCTION}"
BASIC_POLICY = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
SETTINGS = ("LATITUDE", "LONGITUDE", "PLACE_NAME", "TIMEZONE", "UNITS", "CLOCK", "ROTATE")
KINDLE_CONFIG = ROOT / "kindle" / "weather-dash" / "config.local.sh"
TRUST_POLICY = {
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"}, "Action": "sts:AssumeRole"}],
}


def error_code(err: ClientError) -> str:
    return err.response["Error"]["Code"]


def build_package(workdir: Path) -> bytes:
    """Zip render.py, the fonts, and Pillow + tzdata built for Lambda (Linux, arm64)."""
    pkg = workdir / "pkg"
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "--target", str(pkg),
         "--platform", "manylinux_2_28_aarch64", "--implementation", "cp",
         "--python-version", PYTHON_VERSION, "--only-binary=:all:", PILLOW, "tzdata"],
        check=True,
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(pkg.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                z.write(path, path.relative_to(pkg))
        z.write(ROOT / "render.py", "render.py")
        for font in sorted((ROOT / "fonts").iterdir()):
            z.write(font, f"fonts/{font.name}")
    return buf.getvalue()


def ensure_role(iam) -> str:
    try:
        return iam.get_role(RoleName=ROLE)["Role"]["Arn"]
    except ClientError as e:
        if error_code(e) != "NoSuchEntity":
            raise
    arn = iam.create_role(
        RoleName=ROLE, AssumeRolePolicyDocument=json.dumps(TRUST_POLICY),
        Description="Runs the kindle-weather Lambda function (logging only)",
    )["Role"]["Arn"]
    iam.attach_role_policy(RoleName=ROLE, PolicyArn=BASIC_POLICY)
    print(f"created IAM role {ROLE}")
    return arn


def ensure_log_group(logs) -> None:
    try:
        logs.create_log_group(logGroupName=LOG_GROUP)
    except ClientError as e:
        if error_code(e) != "ResourceAlreadyExistsException":
            raise
    logs.put_retention_policy(logGroupName=LOG_GROUP, retentionInDays=14)


def deploy_function(lam, role_arn: str, package: bytes) -> dict:
    """Create or update the function; returns its environment variables."""
    try:
        current = lam.get_function_configuration(FunctionName=FUNCTION)
    except ClientError as e:
        if error_code(e) != "ResourceNotFoundException":
            raise
        current = None
    env = dict(((current or {}).get("Environment") or {}).get("Variables") or {})
    env.setdefault("ACCESS_KEY", secrets.token_urlsafe(24))  # kept across re-deploys
    env.update({k: os.environ[k] for k in SETTINGS if os.environ.get(k)})
    settings = dict(
        Runtime=RUNTIME, Handler="render.lambda_handler", Timeout=30, MemorySize=1024,
        Environment={"Variables": env}, Description="Draws the Kindle weather dashboard PNG on request",
    )
    if current is None:
        for attempt in range(10):
            try:
                lam.create_function(FunctionName=FUNCTION, Role=role_arn, Code={"ZipFile": package},
                                    Architectures=["arm64"], **settings)
                break
            except ClientError as e:
                # A brand-new role takes a few seconds before Lambda can use it.
                if error_code(e) == "InvalidParameterValueException" and "role" in str(e).lower() and attempt < 9:
                    time.sleep(3)
                    continue
                raise
        lam.get_waiter("function_active_v2").wait(FunctionName=FUNCTION)
        print(f"created function {FUNCTION} ({RUNTIME}, arm64)")
    else:
        lam.update_function_code(FunctionName=FUNCTION, ZipFile=package, Architectures=["arm64"])
        lam.get_waiter("function_updated_v2").wait(FunctionName=FUNCTION)
        lam.update_function_configuration(FunctionName=FUNCTION, Role=role_arn, **settings)
        lam.get_waiter("function_updated_v2").wait(FunctionName=FUNCTION)
        print(f"updated function {FUNCTION}")
    return env


def cap_concurrency(lam) -> None:
    """At most two copies at once, so a leaked URL can't run up a bill."""
    try:
        lam.put_function_concurrency(FunctionName=FUNCTION, ReservedConcurrentExecutions=2)
    except ClientError as e:
        print(f"note: couldn't cap concurrency ({error_code(e)}); the account-wide limit still applies")


def ensure_url(lam) -> str:
    try:
        url = lam.get_function_url_config(FunctionName=FUNCTION)["FunctionUrl"]
    except ClientError as e:
        if error_code(e) != "ResourceNotFoundException":
            raise
        url = lam.create_function_url_config(FunctionName=FUNCTION, AuthType="NONE")["FunctionUrl"]
        print("created function URL")
    # Public URL access needs both of these; the second is limited to calls made via the URL.
    grants = (
        ("public-url", {"Action": "lambda:InvokeFunctionUrl", "FunctionUrlAuthType": "NONE"}),
        ("public-url-invoke", {"Action": "lambda:InvokeFunction", "InvokedViaFunctionUrl": True}),
    )
    for sid, grant in grants:
        try:
            lam.add_permission(FunctionName=FUNCTION, StatementId=sid, Principal="*", **grant)
        except ClientError as e:
            if error_code(e) != "ResourceConflictException":  # already granted
                raise
    return url


def write_kindle_config(url: str, key: str) -> None:
    KINDLE_CONFIG.write_text(
        "# Written by aws/deploy.py. Not committed to git: it contains the secret key.\n"
        "# Overrides IMAGE_URLS from config.sh.\n"
        f'IMAGE_URLS="{url}?key={key}"\n'
    )
    KINDLE_CONFIG.chmod(0o600)


def smoke_test(url: str, key: str) -> None:
    problem = ""
    for _ in range(6):  # new permissions can take a few seconds to apply
        started = time.time()
        try:
            with urllib.request.urlopen(f"{url}?key={key}", timeout=60) as resp:
                body = resp.read()
            if body[1:4] == b"PNG":
                print(f"test request with key: OK, {len(body):,} byte PNG in {time.time() - started:.1f}s")
                break
            problem = "response was not a PNG"
        except urllib.error.HTTPError as e:
            problem = f"HTTP {e.code}"
        time.sleep(5)
    else:
        sys.exit(f"test request failed: {problem}")
    try:
        urllib.request.urlopen(url, timeout=60)
        sys.exit("test failed: the URL answered without the key")
    except urllib.error.HTTPError as e:
        print(f"test request without key: refused (HTTP {e.code}), as it should be")


def destroy(lam, iam, logs) -> None:
    steps = (
        lambda: lam.delete_function_url_config(FunctionName=FUNCTION),
        lambda: lam.delete_function(FunctionName=FUNCTION),  # also drops its permissions
        lambda: logs.delete_log_group(logGroupName=LOG_GROUP),
        lambda: iam.detach_role_policy(RoleName=ROLE, PolicyArn=BASIC_POLICY),
        lambda: iam.delete_role(RoleName=ROLE),
    )
    for step in steps:
        try:
            step()
        except ClientError as e:
            if error_code(e) not in ("ResourceNotFoundException", "NoSuchEntity"):
                raise
    KINDLE_CONFIG.unlink(missing_ok=True)
    print("removed the kindle-weather function, its URL, logs and IAM role")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--destroy", action="store_true", help="remove everything this script created")
    args = ap.parse_args()

    session = boto3.Session(region_name=REGION)
    lam, iam, logs = session.client("lambda"), session.client("iam"), session.client("logs")
    print(f"AWS identity: {session.client('sts').get_caller_identity()['Arn']}, region {REGION}")
    if args.destroy:
        destroy(lam, iam, logs)
        return

    with tempfile.TemporaryDirectory() as tmp:
        package = build_package(Path(tmp))
    print(f"built package: {len(package) / 1e6:.1f} MB")
    role_arn = ensure_role(iam)
    ensure_log_group(logs)
    env = deploy_function(lam, role_arn, package)
    cap_concurrency(lam)
    url = ensure_url(lam)
    write_kindle_config(url, env["ACCESS_KEY"])
    smoke_test(url, env["ACCESS_KEY"])
    print(f"\nKindle address saved to {KINDLE_CONFIG.relative_to(ROOT)} (with the key).")
    print("Next: plug in the Kindle and run kindle/install.sh")


if __name__ == "__main__":
    main()
