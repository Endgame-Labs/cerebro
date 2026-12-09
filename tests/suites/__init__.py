"""Conformance suites, one module per contract. A store's are in `cerebro.suites`, where a store author imports them.

A suite is plain test functions that take one fixture, named for the contract. To run a suite against an
implementation, import its tests into a test module and define that fixture there:

    from suites.extraction import *  # noqa: F403

    @pytest.fixture
    def extraction(tmp_path):
        return MyExtraction(tmp_path)
"""
