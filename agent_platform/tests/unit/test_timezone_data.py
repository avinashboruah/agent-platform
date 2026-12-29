"""Browser timezone aliases work even on hosts with incomplete system data."""

import subprocess
import sys

import pytest

from agent_platform.host.profile.models import ProfileAnswers
from agent_platform.shared.contracts import ClientInput


@pytest.mark.parametrize("timezone", ["Asia/Calcutta", "US/Eastern"])
def test_browser_alias_is_valid_in_profile_and_request(timezone):
    assert ProfileAnswers(timezone=timezone).timezone == timezone
    request = ClientInput(text="Help with today", request_key="tz-alias", timezone=timezone)
    assert request.timezone == timezone


def test_packaged_timezone_data_works_without_system_zoneinfo():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from zoneinfo import reset_tzpath; reset_tzpath(()); "
            "from agent_platform.host.profile.models import ProfileAnswers; "
            "from agent_platform.shared.contracts import validate_timezone; "
            "assert ProfileAnswers(timezone='Asia/Calcutta').timezone == 'Asia/Calcutta'; "
            "assert validate_timezone('America/New_York') == 'America/New_York'",
        ],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
