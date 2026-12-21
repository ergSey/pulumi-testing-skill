"""Install the recording mocks before any code under test is imported."""

from pulumi_test_mocks import install_mocks, pulumi_mocks  # noqa: F401  (fixture)

install_mocks()
