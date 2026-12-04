"""Helpers for API tests. Story analysis runs in the background, so a test starts it and waits for the job."""
import time

FINISHED = ("succeeded", "failed", "cancelled")


def wait_for_job(client, job_id, timeout=30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/generation-jobs/{job_id}").json()
        if job["status"] in FINISHED:
            return job
        time.sleep(0.01)
    raise AssertionError(f"job {job_id} did not finish in {timeout} s")


def analyze(client, project_id, timeout=30.0):
    """Start the analysis, wait for it, and return the finished job."""
    response = client.post(f"/api/projects/{project_id}/analyze-story")
    assert response.status_code == 202, response.text
    return wait_for_job(client, response.json()["job_id"], timeout)
