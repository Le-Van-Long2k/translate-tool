from unittest.mock import Mock, patch

from backend.utils.logger import setup_logger


def test_setup_logger_applies_level_to_root_logger():
    root_logger = Mock()
    named_loggers = {}

    def get_logger(name=""):
        if not name:
            return root_logger
        return named_loggers.setdefault(name, Mock())

    with patch("backend.utils.logger.logging.getLogger", side_effect=get_logger):
        setup_logger("DEBUG")

    root_logger.setLevel.assert_called_once_with("DEBUG")
