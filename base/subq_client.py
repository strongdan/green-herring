"""The competition edition has no HTTP transport."""
MAX_REQUEST_BYTES = 480_000


class ClientError(Exception):
    pass


def request(model, body, key):
    raise ClientError("Offline edition")
