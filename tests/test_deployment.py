from unittest.mock import patch

import pytest
from django.core.checks import Error, Warning
from django.core.management.base import CommandError

from core.deployment import check_deployment


def test_domain_review_remains_visible(capsys):
    issues = [Warning("domain", id=code) for code in ("security.W005", "security.W021")]
    with patch("core.deployment.run_checks", return_value=issues):
        check_deployment()
    output = capsys.readouterr().out
    assert all(issue.id in output for issue in issues)


@pytest.mark.parametrize(
    "issue", [Error("failure", id="qa.E001"), Warning("warning", id="security.W003")]
)
def test_unexpected_deployment_findings_fail(issue):
    with patch("core.deployment.run_checks", return_value=[issue]):
        with pytest.raises(CommandError, match=issue.id):
            check_deployment()
