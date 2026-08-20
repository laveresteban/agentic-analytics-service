class ExampleAgent:
    """A tiny agent stub to build on.

    Extend this with planning, action executors, and state persistence.
    """

    def __init__(self):
        # Place to add config, clients (DB, http, storage), etc.
        pass

    def run(self, payload: dict) -> dict:
        """Run a single synchronous step and return a result.

        In a real agent, this would include planning, calling tools, and
        saving observations/state.
        """
        # Echo back payload as placeholder behavior
        return {"echo": payload, "note": "example agent executed"}
