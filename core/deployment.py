from django.core.checks import WARNING, run_checks
from django.core.management.base import CommandError


def check_deployment():
    # These two choices require control over the final domain and its subdomains.
    domain_review = {"security.W005", "security.W021"}
    failures = []
    for issue in run_checks(include_deployment_checks=True):
        if issue.id in domain_review:
            print(f"Domain review pending: {issue.id} {issue.msg}")
        elif issue.level >= WARNING:
            failures.append(str(issue))
    if failures:
        raise CommandError("\n".join(failures))
