from config.settings import base, development


def test_development_settings_preserve_all_scoped_throttle_rates():
    base_rates = base.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
    development_rates = development.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]

    assert set(base_rates) <= set(development_rates)
