"""HTTPS-only HTTP access for the SlopThreshold tools (ST-SEC).

Every outbound request goes through open_https(): the URL scheme is
validated to be https before any request is built, so a stray or
hostile URL can never turn a tool call into a file:// or plain-http
fetch. This is the single audited urlopen site (S310).
"""
import urllib.parse
import urllib.request


class RedirectRefusedError(RuntimeError):
    """A redirect was refused on a request that must not follow one."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):  # noqa: D102 - refuse redirects
        raise RedirectRefusedError("redirect refused; verify the endpoint")


def no_redirect_opener():
    """Opener that refuses redirects.

    urllib's default opener follows redirects and copies request headers
    (including Authorization) to the redirect target, even cross-host.
    Authenticated calls must use this opener so a redirect can never
    carry credentials to another host.
    """
    return urllib.request.build_opener(_NoRedirectHandler())


def open_https(url, data=None, headers=None, timeout=30, opener=None, request_hook=None):
    """Open an https URL; raise ValueError for any other scheme.

    opener: optional urllib opener (e.g. one refusing redirects);
    defaults to urllib.request.urlopen. request_hook: optional
    callable applied to the built Request before opening (used to
    attach surrogate credentials, which mutate the request).
    """
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme != "https":
        raise ValueError(f"refusing non-https URL: {url!r}")
    # Scheme validated above; this Request can only target https.
    req = urllib.request.Request(url, data=data, headers=headers or {})  # noqa: S310 - https scheme enforced above
    if request_hook is not None:
        request_hook(req)
    if opener is not None:
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310 - https scheme enforced above
