import tempfile
import unittest
from pathlib import Path

from fake_github import TOKEN, FakeGitHub, yaml
from app.render_engine.github_api import GitHubClient, GitHubConfig, GitHubError

NEEDS_YAML = unittest.skipIf(yaml is None, "PyYAML is required to read the workflow file")
INPUTS = {"job_id": "job1", "quality": "preview", "release_tag": "stvas-render-job1", "asset_name": "package-job1.zip",
          "package_sha256": "0" * 64, "callback_url": ""}


class ClientCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.gh = FakeGitHub(self)
        self.gh.execute = False  # these tests are about the client, not about rendering
        self.sleeps = []
        self.client = self.make()

    def make(self, **over):
        values = {"token": TOKEN, "repo": "me/story", "api_url": self.gh.url}
        values.update(over)
        return GitHubClient(GitHubConfig(**values), sleep=self.sleeps.append, backoff=2.0)


class ReleaseAndAssetTests(ClientCase):
    def test_a_package_goes_up_and_comes_down_unchanged_and_the_token_never_reaches_the_storage_host(self):
        source = self.tmp / "p.zip"
        source.write_bytes(b"PK-package-bytes" * 5000)
        release = self.client.create_release("stvas-render-job1", "Render package job1", "body")
        self.assertEqual(self.gh.releases[release["id"]]["target_commitish"], "main")
        self.assertTrue(self.gh.releases[release["id"]]["prerelease"])
        self.client.upload_asset(release, source, "package-job1.zip")
        stored = next(iter(self.gh.assets.values()))
        self.assertEqual(stored["data"], source.read_bytes())
        self.assertEqual(stored["content_type"], "application/zip")

        asset = self.client.find_release_asset("stvas-render-job1", "package-job1.zip")
        size = self.client.download_asset(asset["id"], self.tmp / "down" / "p.zip")
        self.assertEqual(size, source.stat().st_size)
        self.assertEqual((self.tmp / "down" / "p.zip").read_bytes(), source.read_bytes())
        self.assertTrue(self.gh.blob_auth, "the download should have been redirected to the storage host")
        self.assertEqual(self.gh.blob_auth, [None] * len(self.gh.blob_auth))

    def test_a_release_without_the_named_file_is_reported(self):
        self.client.create_release("t1", "n", "b")
        with self.assertRaisesRegex(GitHubError, "no file named 'missing.zip'"):
            self.client.find_release_asset("t1", "missing.zip")

    def test_a_download_larger_than_the_limit_is_stopped(self):
        release = self.client.create_release("t2", "n", "b")
        (self.tmp / "big.zip").write_bytes(b"x" * 3000)
        self.client.upload_asset(release, self.tmp / "big.zip", "big.zip")
        asset = self.client.find_release_asset("t2", "big.zip")
        with self.assertRaisesRegex(GitHubError, "larger than"):
            self.client.download_asset(asset["id"], self.tmp / "o.zip", limit=1000)

    def test_deleting_the_release_and_the_tag(self):
        release = self.client.create_release("t3", "n", "b")
        self.client.delete_release(release["id"])
        self.client.delete_tag("t3")
        self.assertEqual((self.gh.releases, self.gh.tags), ({}, set()))
        with self.assertRaises(GitHubError) as caught:
            self.client.delete_tag("t3")
        self.assertEqual(caught.exception.status, 422)


@NEEDS_YAML
class DispatchTests(ClientCase):
    def test_the_run_id_comes_back_when_github_gives_it(self):
        run = self.client.dispatch(INPUTS)
        self.assertIn(run["id"], self.gh.runs)
        self.assertEqual(run["html_url"], f"https://github.com/me/story/actions/runs/{run['id']}")
        self.assertEqual(self.gh.runs[run["id"]].title, "stvas-render job1")

    def test_the_older_empty_answer_gives_none_and_the_run_is_then_found_by_its_title(self):
        self.gh.dispatch_returns_run_id = False
        self.assertIsNone(self.client.dispatch(INPUTS))
        run = self.client.find_run("job1", "2026-01-01T00:00:00Z")
        self.assertEqual(run["id"], next(iter(self.gh.runs)))
        self.assertIsNone(self.client.find_run("some-other-job", "2026-01-01T00:00:00Z"))
        self.assertTrue(any("created=%3E%3D2026-01-01T00%3A00%3A00Z" in p for _, p in self.gh.requests))

    def test_a_server_that_does_not_know_return_run_details_is_asked_again_without_it(self):
        self.gh.legacy_dispatch = True
        self.assertIsNone(self.client.dispatch(INPUTS))
        self.assertEqual(self.gh.count("POST", "dispatches"), 2)
        self.assertEqual(len(self.gh.runs), 1)

    def test_inputs_the_workflow_does_not_declare_or_misses_are_refused_like_github_does(self):
        with self.assertRaisesRegex(GitHubError, "Unexpected inputs"):
            self.client.dispatch({**INPUTS, "surprise": "1"})
        with self.assertRaisesRegex(GitHubError, "Required input"):
            self.client.dispatch({k: v for k, v in INPUTS.items() if k != "job_id"})

    def test_a_branch_that_does_not_exist_is_explained(self):
        with self.assertRaisesRegex(GitHubError, "No ref found"):
            self.make(ref="nope").dispatch(INPUTS)


class RunTests(ClientCase):
    def test_artifacts_and_steps_of_a_missing_run_are_not_found(self):
        for call in (lambda: self.client.get_run(1), lambda: self.client.list_steps(1)):
            with self.assertRaises(GitHubError) as caught:
                call()
            self.assertEqual(caught.exception.status, 404)

    def test_deleting_an_artifact_that_is_gone_says_not_found(self):
        with self.assertRaises(GitHubError) as caught:
            self.client.delete_artifact(1)
        self.assertEqual(caught.exception.status, 404)


class RetryAndErrorTests(ClientCase):
    def test_a_server_error_is_retried_with_growing_waits_and_then_succeeds(self):
        self.gh.inject("GET", r"/repos/me/story$", 503, times=2)
        self.assertEqual(self.client.get_repo()["full_name"], "me/story")
        self.assertEqual(self.sleeps, [2.0, 4.0])

    def test_a_server_that_keeps_failing_gives_a_retryable_error_after_three_tries(self):
        self.gh.inject("GET", r"/repos/me/story$", 502, times=10)
        with self.assertRaises(GitHubError) as caught:
            self.client.get_repo()
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(self.gh.count("GET", r"/repos/me/story$"), 3)

    def test_a_refused_token_is_not_retried_and_the_message_never_contains_the_token(self):
        client = self.make(token="ghp_SECRETSECRET")
        with self.assertRaises(GitHubError) as caught:
            client.get_repo()
        error = caught.exception
        self.assertEqual(error.status, 401)
        self.assertFalse(error.retryable)
        self.assertIn("GITHUB_RENDER_TOKEN", str(error))
        self.assertNotIn("ghp_SECRETSECRET", str(error) + repr(error))
        self.assertEqual(self.gh.count("GET", r"/repos/me/story$"), 1)
        self.assertNotIn("ghp_SECRETSECRET", repr(client.config))

    def test_a_wrong_repository_says_what_to_check(self):
        with self.assertRaisesRegex(GitHubError, "GITHUB_RENDER_REPO"):
            self.make(repo="me/other").get_repo()

    def test_a_rate_limit_waits_as_told_and_a_plain_403_is_not_retried(self):
        self.gh.inject("GET", r"/repos/me/story$", 403, headers={"Retry-After": "7"})
        self.client.get_repo()
        self.assertEqual(self.sleeps, [7.0])
        self.gh.inject("GET", r"/repos/me/story$", 403, times=5)
        with self.assertRaises(GitHubError) as caught:
            self.client.get_repo()
        self.assertEqual(caught.exception.status, 403)
        self.assertIn("permission", str(caught.exception))
        self.assertEqual(self.gh.count("GET", r"/repos/me/story$"), 3)  # 2 earlier + 1 here, no retries of the 403

    def test_a_github_that_cannot_be_reached_is_a_retryable_error(self):
        client = GitHubClient(GitHubConfig(token=TOKEN, repo="me/story", api_url="http://127.0.0.1:9"),
                              sleep=self.sleeps.append, attempts=2)
        with self.assertRaisesRegex(GitHubError, "could not be reached") as caught:
            client.get_repo()
        self.assertTrue(caught.exception.retryable)
        self.assertEqual(len(self.sleeps), 1)


class SetupCheckTests(ClientCase):
    def test_a_good_setup_passes_all_three_checks(self):
        checks = self.client.check_setup()
        self.assertEqual([(c["key"], c["ok"]) for c in checks], [("repository", True), ("branch", True), ("workflow", True)])

    def test_it_stops_at_the_first_problem_and_says_it(self):
        checks = self.make(repo="me/other").check_setup()
        self.assertEqual([(c["key"], c["ok"]) for c in checks], [("repository", False)])
        checks = self.make(ref="nope").check_setup()
        self.assertEqual([(c["key"], c["ok"]) for c in checks], [("repository", True), ("branch", False)])
        checks = self.make(workflow="other.yml").check_setup()
        self.assertEqual([(c["key"], c["ok"]) for c in checks][-1], ("workflow", False))

    def test_a_disabled_workflow_is_reported(self):
        self.gh.workflow_state = "disabled_manually"
        last = self.client.check_setup()[-1]
        self.assertFalse(last["ok"])
        self.assertIn("disabled_manually", last["message"])


class ConfigTests(unittest.TestCase):
    def test_missing_names_the_environment_variables_to_set(self):
        self.assertEqual(GitHubConfig().missing(), ["GITHUB_RENDER_TOKEN", "GITHUB_RENDER_REPO"])
        self.assertEqual(GitHubConfig(token="t", repo="owner").missing(), ["GITHUB_RENDER_REPO"])
        self.assertEqual(GitHubConfig(token="t", repo="a/b/c").missing(), ["GITHUB_RENDER_REPO"])
        self.assertEqual(GitHubConfig(token="t", repo="a/").missing(), ["GITHUB_RENDER_REPO"])
        self.assertTrue(GitHubConfig(token="t", repo="a/b").configured)

    def test_callbacks_need_both_an_address_and_a_secret(self):
        self.assertFalse(GitHubConfig(callback_url="https://x").callbacks_enabled)
        self.assertFalse(GitHubConfig(callback_secret="s").callbacks_enabled)
        self.assertTrue(GitHubConfig(callback_url="https://x", callback_secret="s").callbacks_enabled)


if __name__ == "__main__":
    unittest.main()
