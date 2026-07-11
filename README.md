# CodePom SonarQube Agent

This repository contains the **CodePom SonarQube Agent**, which automatically pulls unresolved issues from SonarQube, runs git blame analysis, triages violations, and calls **CodePom Core** APIs to submit fixing jobs.

## Directory Structure
* `main.py`: Main entrypoint for querying SonarQube issues and running triage.
* `requirements.txt`: Python package dependencies.
