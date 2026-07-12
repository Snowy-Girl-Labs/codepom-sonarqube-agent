#!/usr/bin/env python3
import os
import sys
import subprocess
import requests
from typing import List, Optional
from pydantic import BaseModel, Field

# Input schema representing a SonarQube issue
class SonarIssue(BaseModel):
    key: str
    rule: str
    severity: str
    component: str  # Project:FilePath
    line: Optional[int] = None
    message: str

class TriageReport(BaseModel):
    issue_key: str
    is_valid: bool
    author_email: Optional[str]
    action_taken: str


class SonarQubeJobPayload(BaseModel):
    issue_key: str
    rule_key: str
    file_path: str
    line_number: Optional[int] = None
    message: str
    severity: str
    assignee_email: Optional[str] = None


class JobSubmission(BaseModel):
    job_type: str
    payload: SonarQubeJobPayload
    idempotency_key: str


def get_scm_author(file_path: str, line_number: int) -> Optional[str]:
    """Runs a local git blame to find the email of the author who changed the line."""
    if not os.path.exists(file_path):
        return None
    try:
        cmd = ["git", "blame", "-L", f"{line_number},{line_number}", "--porcelain", file_path]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        for line in res.stdout.splitlines():
            if line.startswith("author-mail "):
                return line.split(" ", 1)[1].strip("<>")
    except Exception:
        pass
    return None


def fetch_sonarqube_issues(host: str, token: str, project_key: str, assignee: Optional[str] = None) -> List[SonarIssue]:
    """Queries SonarQube for unresolved Major/Critical issues."""
    url = f"{host}/api/issues/search"
    params = {
        "componentKeys": project_key,
        "resolved": "false",
        "severities": "MAJOR,CRITICAL,BLOCKER"
    }
    if assignee:
        params["assignees"] = assignee
    res = requests.get(url, auth=(token, ""), params=params)
    res.raise_for_status()
    issues_data = res.json().get("issues", [])
    return [SonarIssue(**i) for i in issues_data]


def submit_to_codepom_core(core_url: str, jwt_token: str, issue: SonarIssue, author_email: Optional[str]) -> bool:
    """Submits the triage job to the CodePom Core service."""
    url = f"{core_url}/api/v1/jobs/submit"
    headers = {
        "Authorization": f"Bearer {jwt_token}",
        "Content-Type": "application/json"
    }
    file_path = issue.component.split(":", 1)[-1]
    try:
        # Formulate and validate using Pydantic
        payload_model = SonarQubeJobPayload(
            issue_key=issue.key,
            rule_key=issue.rule,
            file_path=file_path,
            line_number=issue.line,
            message=issue.message,
            severity=issue.severity,
            assignee_email=author_email
        )
        submission = JobSubmission(
            job_type="sonarqube_triage",
            payload=payload_model,
            idempotency_key=f"sq_{issue.key}"
        )
        payload = submission.model_dump()
    except Exception as e:
        print(f"Validation failed: {e}", file=sys.stderr)
        return False

    try:
        res = requests.post(url, headers=headers, json=payload, timeout=10)
        return res.status_code in [200, 202]
    except Exception as e:
        print(f"Failed to connect to CodePom Core: {e}", file=sys.stderr)
        return False


def main():
    sq_host = os.getenv("SONARQUBE_HOST", "https://sonarqube.snowygirl.com")
    sq_token = os.getenv("SONARQUBE_TOKEN")
    project_key = os.getenv("SONARQUBE_PROJECT", "dangeReis_codepom")
    core_url = os.getenv("CODEPOM_CORE_URL")
    jwt_token = os.getenv("CODEPOM_JWT_TOKEN", "production-jwt-token")
    assignee = os.getenv("SONARQUBE_ASSIGNEE", "snowy")

    if not sq_token or not core_url:
        print("Missing required environment variables (SONARQUBE_TOKEN, CODEPOM_CORE_URL).", file=sys.stderr)
        sys.exit(1)

    print(f"🐾 Pulling issues from SonarQube: {sq_host} (Assignee: {assignee})...")
    try:
        issues = fetch_sonarqube_issues(sq_host, sq_token, project_key, assignee)
    except Exception as e:
        print(f"Failed to fetch SonarQube issues: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(issues)} open Major/Critical issues.")
    for issue in issues:
        file_path = issue.component.split(":", 1)[-1]
        line = issue.line or 1
        author_email = get_scm_author(file_path, line)
        
        print(f"Triaging issue {issue.key} at {file_path}:{line} (Author: {author_email})...")
        success = submit_to_codepom_core(core_url, jwt_token, issue, author_email)
        if success:
            print(f"✅ Issue {issue.key} successfully submitted to CodePom Core.")
        else:
            print(f"❌ Failed to submit issue {issue.key} to CodePom Core.")

if __name__ == "__main__":
    main()
