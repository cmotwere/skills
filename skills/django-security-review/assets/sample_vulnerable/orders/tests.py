# Sample test file: credentials here are reported as low.
def test_login(client):
    client.login(username="alice", password="pass12345")  # launch-check: ignore (sample fixture)
