"""Gap slice N: container/IaC lint (zh iac).

Unittest style: the CI tool unit-test step runs unittest
without pytest. assertEqual(actual, expected) throughout.
hadolint/tflint/Checkov/Conftest are not CI dependencies, so
the external seam is mocked: built-in checks must grade
without them and name each missing tool as a skip.
"""

import os
import pathlib
import sys
import tempfile
import types as _types
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import zh


def _args(command="iac", **overrides):
    base = {"staged": False, "diff": False, "base": None,
            "command": command}
    base.update(overrides)
    return _types.SimpleNamespace(**base)


CLEAN_DOCKERFILE = (
    "FROM python:3.12-slim AS app\n"
    "RUN apt-get update && apt-get install -y curl "
    "&& rm -rf /var/lib/apt/lists/*\n"
    "USER 1000\n"
    "CMD [\"python\", \"app.py\"]\n")
CLEAN_COMPOSE = (
    "services:\n"
    "  web:\n"
    "    image: nginx:1.27\n"
    "    ports:\n"
    "      - \"8080:80\"\n")
CLEAN_K8S = (
    "apiVersion: apps/v1\n"
    "kind: Deployment\n"
    "metadata:\n"
    "  name: web\n"
    "spec:\n"
    "  template:\n"
    "    spec:\n"
    "      securityContext:\n"
    "        runAsNonRoot: true\n"
    "        runAsUser: 1000\n"
    "      containers:\n"
    "        - name: web\n"
    "          image: nginx:1.27\n")
CLEAN_TF = (
    "resource \"aws_security_group\" \"web\" {\n"
    "  ingress {\n"
    "    cidr_blocks = [\"10.0.0.0/8\"]\n"
    "  }\n"
    "  egress {\n"
    "    cidr_blocks = [\"0.0.0.0/0\"]\n"
    "  }\n"
    "}\n"
    "resource \"aws_s3_bucket\" \"data\" {}\n"
    "resource \"aws_s3_bucket_public_access_block\" \"data\" {\n"
    "  block_public_acls = true\n"
    "  block_public_policy = true\n"
    "}\n")


class _TmpRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.getcwd()
        os.chdir(self._tmp.name)
        self._config = zh.ZH_CONFIG
        zh.ZH_CONFIG = {}
        # Deterministic seam: no external IaC tool unless a
        # test installs a fake.
        patcher = mock.patch.object(zh.shutil, "which",
                                    return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        zh.ZH_CONFIG = self._config
        os.chdir(self._old)
        self._tmp.cleanup()

    def write(self, name, text):
        path = pathlib.Path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def iac(self, **overrides):
        return zh.check_iac(_args(**overrides))


class OptInTests(_TmpRepo):
    def test_composite_skips_until_declared(self):
        self.write("Dockerfile", CLEAN_DOCKERFILE)
        res = self.iac(command="pr")
        self.assertEqual(res["status"], "skip")
        self.assertIn("opt-in, default off", res["detail"])
        self.assertIn("hadolint", res["detail"])
        self.assertIn("Checkov", res["detail"])

    def test_declared_block_grades_in_pr(self):
        zh.ZH_CONFIG = {"iac": {"enabled": True}}
        self.write("Dockerfile", CLEAN_DOCKERFILE)
        self.assertEqual(self.iac(command="pr")["status"],
                         "pass")

    def test_enabled_false_skips_pr_direct_still_runs(self):
        zh.ZH_CONFIG = {"iac": {"enabled": False}}
        self.write("Dockerfile", CLEAN_DOCKERFILE)
        self.assertEqual(self.iac(command="pr")["status"],
                         "skip")
        self.assertEqual(self.iac()["status"], "pass")

    def test_unknown_key_fails_named(self):
        zh.ZH_CONFIG = {"iac": {"enabeld": True}}
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("unknown key(s) enabeld", res["detail"])

    def test_non_bool_enabled_fails(self):
        zh.ZH_CONFIG = {"iac": {"enabled": "yes"}}
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("enabled must be", res["detail"])

    def test_allow_must_be_a_list(self):
        zh.ZH_CONFIG = {"iac": {"allow": "Dockerfile"}}
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("allow must be a list", res["detail"])

    def test_no_iac_files_skips_with_position(self):
        self.write("README.md", "# hi\n")
        self.write("app.yml", "name: app\n")
        self.write("appsettings.json", '{"Port": 80}\n')
        res = self.iac()
        self.assertEqual(res["status"], "skip")
        self.assertIn("position:", res["detail"])

    def test_wiring_granular_and_pr_not_check(self):
        self.assertEqual(zh.GRANULAR["iac"], zh.check_iac)
        self.assertIn("iac", zh.COMPOSITES["pr"])
        self.assertNotIn("iac", zh.COMPOSITES["check"])
        self.assertIn("iac", zh._DIFF_WHOLE_REPO_CHECKS)
        self.assertEqual(zh._DIFF_RELEVANCE_PREDICATES["iac"],
                         zh._iac_relevant)

    def test_allow_path_and_kind(self):
        zh.ZH_CONFIG = {"iac": {
            "allow": ["Dockerfile:dockerfile-no-user"]}}
        self.write("Dockerfile", "FROM python:3.12-slim\n")
        self.assertEqual(self.iac()["status"], "pass")


class DockerfileTests(_TmpRepo):
    def test_clean_passes_and_names_hadolint_skip(self):
        self.write("Dockerfile", CLEAN_DOCKERFILE)
        res = self.iac()
        self.assertEqual(res["status"], "pass")
        self.assertIn("skipped: hadolint not installed",
                      res["detail"])
        self.assertIn("skipped: checkov not installed",
                      res["detail"])
        self.assertNotIn("tflint", res["detail"])
        self.assertIn("1 dockerfile", res["detail"])

    def test_latest_and_untagged_base_fail(self):
        self.write("Dockerfile",
                   "FROM python:latest\nUSER 1000\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("Dockerfile:1 dockerfile-unpinned-base",
                      res["detail"])
        self.write("Dockerfile", "FROM python\nUSER 1000\n")
        self.assertEqual(self.iac()["status"], "fail")

    def test_digest_and_stage_alias_pass(self):
        self.write(
            "Dockerfile",
            "FROM python@sha256:abc123 AS build\n"
            "FROM build\nUSER app\n")
        self.assertEqual(self.iac()["status"], "pass")

    def test_root_final_stage_fails_missing_user_warns(self):
        self.write("Dockerfile",
                   "FROM python:3.12 AS build\nUSER root\n"
                   "FROM python:3.12-slim\nUSER root\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("dockerfile-root-user", res["detail"])
        self.write("Dockerfile", "FROM python:3.12-slim\n")
        res = self.iac()
        self.assertEqual(res["status"], "warn")
        self.assertIn("dockerfile-no-user", res["detail"])

    def test_builder_root_final_non_root_passes(self):
        self.write("Dockerfile",
                   "FROM python:3.12 AS build\nUSER root\n"
                   "FROM python:3.12-slim\nUSER 1000\n")
        self.assertEqual(self.iac()["status"], "pass")

    def test_secret_env_and_arg_fail_reference_passes(self):
        self.write("Dockerfile",
                   "FROM python:3.12-slim\n"
                   "ENV API_KEY=hunter2\nUSER 1000\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("dockerfile-secret-env", res["detail"])
        self.write("Dockerfile",
                   "FROM python:3.12-slim\n"
                   "ARG DB_PASSWORD=hunter2\nUSER 1000\n")
        self.assertEqual(self.iac()["status"], "fail")
        self.write("Dockerfile",
                   "FROM python:3.12-slim\n"
                   "ENV API_KEY_FILE=/run/secrets/key\n"
                   "USER 1000\n")
        self.assertEqual(self.iac()["status"], "pass")

    def test_curl_pipe_sh_fails(self):
        self.write("Dockerfile",
                   "FROM python:3.12-slim\n"
                   "RUN curl -fsSL https://example.com/i.sh "
                   "| sh\nUSER 1000\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("dockerfile-download-exec",
                      res["detail"])

    def test_apt_without_cleanup_warns(self):
        self.write("Dockerfile",
                   "FROM python:3.12-slim\n"
                   "RUN apt-get update && apt-get install "
                   "-y curl\nUSER 1000\n")
        res = self.iac()
        self.assertEqual(res["status"], "warn")
        self.assertIn("dockerfile-package-cache",
                      res["detail"])


class ComposeTests(_TmpRepo):
    def test_clean_compose_passes(self):
        self.write("docker-compose.yml", CLEAN_COMPOSE)
        res = self.iac()
        self.assertEqual(res["status"], "pass")
        self.assertIn("1 compose", res["detail"])
        self.assertIn("skipped: conftest not installed",
                      res["detail"])

    def test_privileged_and_host_network_fail(self):
        self.write("compose.yaml",
                   "services:\n  web:\n"
                   "    image: nginx:1.27\n"
                   "    privileged: true\n"
                   "    network_mode: host\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("compose-privileged", res["detail"])
        self.assertIn("compose-host-namespace", res["detail"])

    def test_zh_compose_ok_marker_justifies(self):
        self.write("compose.yaml",
                   "services:\n  agent:\n"
                   "    image: agent:1.0\n"
                   "    # zh-compose-ok: host agent by design\n"
                   "    privileged: true\n")
        self.assertEqual(self.iac()["status"], "pass")

    def test_latest_image_and_secret_env_fail(self):
        self.write("docker-compose.yml",
                   "services:\n  web:\n"
                   "    image: nginx:latest\n"
                   "    environment:\n"
                   "      - DB_PASSWORD=hunter2\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("compose-unpinned-image", res["detail"])
        self.assertIn("compose-secret-env", res["detail"])


class KubernetesTests(_TmpRepo):
    def test_clean_manifest_passes(self):
        self.write("k8s/web.yaml", CLEAN_K8S)
        res = self.iac()
        self.assertEqual(res["status"], "pass")
        self.assertIn("1 kubernetes", res["detail"])

    def test_privileged_hostnetwork_root_latest_fail(self):
        self.write("web.yaml",
                   "apiVersion: v1\nkind: Pod\n"
                   "spec:\n"
                   "  hostNetwork: true\n"
                   "  containers:\n"
                   "    - name: web\n"
                   "      image: nginx:latest\n"
                   "      securityContext:\n"
                   "        privileged: true\n"
                   "        runAsUser: 0\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        for kind in ("k8s-privileged", "k8s-host-namespace",
                     "k8s-root-user", "k8s-unpinned-image"):
            self.assertIn(kind, res["detail"])

    def test_missing_run_as_non_root_warns(self):
        self.write("web.yaml",
                   "apiVersion: apps/v1\nkind: Deployment\n"
                   "spec:\n  template:\n    spec:\n"
                   "      containers:\n"
                   "        - image: nginx:1.27\n")
        res = self.iac()
        self.assertEqual(res["status"], "warn")
        self.assertIn("k8s-run-as-non-root-missing",
                      res["detail"])

    def test_non_k8s_yaml_is_not_graded(self):
        self.write(".github/workflows/ci.yml",
                   "name: ci\non: push\n")
        self.assertEqual(self.iac()["status"], "skip")


class TerraformTests(_TmpRepo):
    def test_clean_tf_passes_egress_open_is_fine(self):
        self.write("main.tf", CLEAN_TF)
        res = self.iac()
        self.assertEqual(res["status"], "pass")
        self.assertIn("skipped: tflint not installed",
                      res["detail"])
        self.assertIn("1 terraform", res["detail"])

    def test_public_ingress_fails(self):
        self.write("main.tf",
                   "resource \"aws_security_group\" \"web\" {\n"
                   "  ingress {\n"
                   "    cidr_blocks = [\"0.0.0.0/0\"]\n"
                   "  }\n}\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("terraform-public-ingress",
                      res["detail"])

    def test_public_bucket_and_unencrypted_fail(self):
        self.write("main.tf",
                   "resource \"aws_s3_bucket\" \"data\" {\n"
                   "  acl = \"public-read\"\n}\n"
                   "resource \"aws_db_instance\" \"db\" {\n"
                   "  storage_encrypted = false\n"
                   "  publicly_accessible = true\n}\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("terraform-public-bucket", res["detail"])
        self.assertIn("terraform-unencrypted", res["detail"])
        self.assertIn("terraform-public-access",
                      res["detail"])

    def test_bucket_without_public_block_warns(self):
        self.write("main.tf",
                   "resource \"aws_s3_bucket\" \"data\" {}\n")
        res = self.iac()
        self.assertEqual(res["status"], "warn")
        self.assertIn("aws_s3_bucket_public_access_block",
                      res["detail"])

    def test_secret_literal_fails_variable_passes(self):
        self.write("main.tf",
                   "resource \"aws_db_instance\" \"db\" {\n"
                   "  password = \"hunter2\"\n"
                   "  storage_encrypted = true\n}\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("terraform-secret-literal",
                      res["detail"])
        self.write("main.tf",
                   "resource \"aws_db_instance\" \"db\" {\n"
                   "  password = var.db_password\n"
                   "  storage_encrypted = true\n}\n")
        self.assertEqual(self.iac()["status"], "pass")


class BicepArmTests(_TmpRepo):
    def test_bicep_public_blob_and_http_fail(self):
        self.write("main.bicep",
                   "resource storage 'Microsoft.Storage/"
                   "storageAccounts@2023-01-01' = {\n"
                   "  properties: {\n"
                   "    allowBlobPublicAccess: true\n"
                   "    supportsHttpsTrafficOnly: false\n"
                   "  }\n}\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("bicep-public-blob", res["detail"])
        self.assertIn("bicep-plain-http", res["detail"])
        self.assertIn("1 bicep", res["detail"])

    def test_bicep_clean_passes(self):
        self.write("main.bicep",
                   "@secure()\nparam adminPassword string\n"
                   "resource storage 'Microsoft.Storage/"
                   "storageAccounts@2023-01-01' = {\n"
                   "  properties: {\n"
                   "    allowBlobPublicAccess: false\n"
                   "    supportsHttpsTrafficOnly: true\n"
                   "    minimumTlsVersion: 'TLS1_2'\n"
                   "  }\n}\n")
        self.assertEqual(self.iac()["status"], "pass")

    def test_arm_public_ingress_fails(self):
        self.write("azuredeploy.json",
                   '{\n  "$schema": "https://schema.'
                   'management.azure.com/schemas/2019-04-01/'
                   'deploymentTemplate.json#",\n'
                   '  "resources": [{\n'
                   '    "type": "Microsoft.Network/'
                   'networkSecurityGroups",\n'
                   '    "properties": {"securityRules": [{\n'
                   '      "properties": {\n'
                   '        "sourceAddressPrefix": "*"\n'
                   "      }}]}\n  }]\n}\n")
        res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("arm-public-ingress", res["detail"])
        self.assertIn("1 arm", res["detail"])


class ExternalToolTests(_TmpRepo):
    def _which(self, installed):
        return lambda name: (f"/usr/bin/{name}"
                             if name in installed else None)

    def test_hadolint_runs_when_installed(self):
        self.write("Dockerfile", CLEAN_DOCKERFILE)
        calls = []

        def fake_run(cmd, cwd=None, timeout=None):
            calls.append(cmd)
            return 1, "Dockerfile:2 DL3008 pin versions"

        with mock.patch.object(
                zh.shutil, "which",
                side_effect=self._which({"hadolint"})), \
                mock.patch.object(zh, "run",
                                  side_effect=fake_run):
            res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("hadolint graded 1 Dockerfile(s)",
                      res["detail"])
        self.assertIn("DL3008", res["detail"])
        self.assertEqual(calls[0][0], "hadolint")

    def test_tflint_and_checkov_run_when_installed(self):
        self.write("main.tf", CLEAN_TF)
        seen = []

        def fake_run(cmd, cwd=None, timeout=None):
            seen.append(cmd[0])
            return 0, ""

        with mock.patch.object(
                zh.shutil, "which",
                side_effect=self._which(
                    {"tflint", "checkov"})), \
                mock.patch.object(zh, "run",
                                  side_effect=fake_run):
            res = self.iac()
        self.assertEqual(res["status"], "pass")
        self.assertEqual(sorted(seen), ["checkov", "tflint"])
        self.assertIn("tflint graded 1 Terraform directory",
                      res["detail"])
        self.assertIn("checkov graded 1 IaC file(s)",
                      res["detail"])
        self.assertIn("skipped: conftest not installed",
                      res["detail"])

    def test_conftest_without_policy_is_named_skip(self):
        self.write("k8s/web.yaml", CLEAN_K8S)
        with mock.patch.object(
                zh.shutil, "which",
                side_effect=self._which({"conftest"})):
            res = self.iac()
        self.assertEqual(res["status"], "pass")
        self.assertIn("conftest installed but no policy/",
                      res["detail"])

    def test_conftest_with_policy_runs(self):
        self.write("k8s/web.yaml", CLEAN_K8S)
        self.write("policy/main.rego", "package main\n")
        seen = []

        def fake_run(cmd, cwd=None, timeout=None):
            seen.append(cmd)
            return 1, "FAIL - k8s/web.yaml - main - denied"

        with mock.patch.object(
                zh.shutil, "which",
                side_effect=self._which({"conftest"})), \
                mock.patch.object(zh, "run",
                                  side_effect=fake_run):
            res = self.iac()
        self.assertEqual(res["status"], "fail")
        self.assertIn("conftest graded 1 file(s) against "
                      "policy/", res["detail"])
        self.assertEqual(seen[0][:2], ["conftest", "test"])


if __name__ == "__main__":
    unittest.main()
