"""The tests every store runs, as docs/stores/README.md says: `store` for the `Store` contract and `index` for the search
index a store gives. Each is plain test functions that take one fixture, named for the contract, and needs pytest:

    from cerebro.suites.store import *  # noqa: F403

    @pytest.fixture
    def store(tmp_path):
        return MyStore(tmp_path)
"""
