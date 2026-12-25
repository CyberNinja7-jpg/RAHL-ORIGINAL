"""Safe, read-only web search and page-reading tools for RAHL."""

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.parse import urlparse, urlencode, urljoin, parse_qs

import requests


class WebSecurityError(PermissionError):
    pass


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self.in_title = False
        self.skip_depth = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)

        if tag == "title":
            self.in_title = True

        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth += 1

        if tag in {"p", "div", "br", "li", "h1", "h2", "h3",
                   "section", "article", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

        if tag in {"script", "style", "noscript", "svg"}:
            self.skip_depth = max(0, self.skip_depth - 1)

        if tag in {"p", "div", "br", "li", "h1", "h2", "h3",
                   "section", "article", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data

        if not self.skip_depth:
            text = data.strip()
            if text:
                self.parts.append(text)

    def result(self):
        return "\n".join(
            line.strip() for line in "".join(self.parts).splitlines()
            if line.strip()
        )


class _SearchParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.results = []
        self.current = None
        self.capture = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = attrs.get("class", "").split()

        if tag == "a" and "result__a" in classes:
            self.current = {
                "title": "",
                "url": attrs.get("href", ""),
            }
            self.capture = True

    def handle_data(self, data):
        if self.capture and self.current is not None:
            self.current["title"] += data

    def handle_endtag(self, tag):
        if tag == "a" and self.capture and self.current:
            if self.current["title"].strip() and self.current["url"]:
                self.results.append(self.current)

            self.current = None
            self.capture = False


class RAHLWebTools:
    """Read-only internet tools with URL and redirect validation."""

    def __init__(self, timeout=20, max_bytes=2000000):
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "RAHL-WebResearch/1.0",
            "Accept": "text/html,application/xhtml+xml",
        })

    @staticmethod
    def validate_url(url):
        if not isinstance(url, str) or len(url) > 2048:
            raise ValueError("A valid URL is required.")

        parsed = urlparse(url)

        if parsed.scheme not in {"http", "https"}:
            raise WebSecurityError("Only HTTP and HTTPS URLs are permitted.")

        if not parsed.hostname or parsed.username or parsed.password:
            raise WebSecurityError("Invalid or credential-bearing URL.")

        if parsed.port not in {None, 80, 443}:
            raise WebSecurityError("Non-standard URL ports are blocked.")

        hostname = parsed.hostname.lower()

        if hostname == "localhost" or hostname.endswith(".localhost"):
            raise WebSecurityError("Localhost access is blocked.")

        try:
            addresses = {
                item[4][0]
                for item in socket.getaddrinfo(
                    hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
                )
            }
        except socket.gaierror as exc:
            raise WebSecurityError("The website hostname could not be resolved.") from exc

        if not addresses:
            raise WebSecurityError("The website has no resolved addresses.")

        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global:
                raise WebSecurityError(
                    "Private, local and non-public network addresses are blocked."
                )

        return url

    def _get(self, url):
        current = url

        for _ in range(6):
            self.validate_url(current)

            response = self.session.get(
                current,
                timeout=self.timeout,
                allow_redirects=False,
                stream=True,
            )

            if response.is_redirect or response.is_permanent_redirect:
                location = response.headers.get("Location")
                response.close()

                if not location:
                    raise ValueError("Redirect did not provide a destination.")

                current = urljoin(current, location)
                continue

            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "").lower()

            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                response.close()
                raise ValueError("The destination did not return an HTML page.")

            chunks = []
            size = 0

            for chunk in response.iter_content(16384):
                size += len(chunk)
                if size > self.max_bytes:
                    response.close()
                    raise ValueError("Web page exceeds the permitted size.")
                chunks.append(chunk)

            response.close()
            return b"".join(chunks), response.encoding or "utf-8", current

        raise ValueError("Too many website redirects.")

    def web_search(self, query, max_results=5):
        if not isinstance(query, str) or not query.strip():
            raise ValueError("A search query is required.")

        if len(query) > 500:
            raise ValueError("Search query is too long.")

        if not isinstance(max_results, int) or not 1 <= max_results <= 10:
            raise ValueError("max_results must be between 1 and 10.")

        endpoint = "https://html.duckduckgo.com/html/?" + urlencode({
            "q": query.strip()
        })

        response = self.session.get(
            endpoint,
            timeout=self.timeout,
            headers={"User-Agent": "Mozilla/5.0 RAHL-WebResearch/1.0"},
         allow_redirects=False)
        response.raise_for_status()

        parser = _SearchParser()
        parser.feed(response.text)

        results = []

        for item in parser.results:
            try:
                raw_url = item["url"].strip()

                # Normalize protocol-relative DuckDuckGo result URLs.
                normalized = urljoin("https://duckduckgo.com/", raw_url)
                parsed = urlparse(normalized)

                # Extract the real destination from DuckDuckGo redirects.
                if parsed.hostname == "duckduckgo.com" and parsed.path.startswith("/l/"):
                    destinations = parse_qs(parsed.query).get("uddg", [])
                    if not destinations:
                        continue
                    destination = destinations[0]
                else:
                    destination = normalized

                # Validate the actual destination, never bypass URL security.
                self.validate_url(destination)

            except (ValueError, WebSecurityError):
                continue

            results.append({
                "title": item["title"].strip(),
                "url": destination,
            })

            if len(results) >= max_results:
                break

        return {
            "query": query,
            "result_count": len(results),
            "results": results,
        }

    def open_web_page(self, url, max_chars=12000):
        if not isinstance(max_chars, int) or not 500 <= max_chars <= 30000:
            raise ValueError("max_chars must be between 500 and 30000.")

        content, encoding, final_url = self._get(url)

        try:
            html = content.decode(encoding, errors="replace")
        except LookupError:
            html = content.decode("utf-8", errors="replace")

        parser = _PageParser()
        parser.feed(html)

        return {
            "url": final_url,
            "title": parser.title.strip(),
            "content": parser.result()[:max_chars],
            "truncated": len(parser.result()) > max_chars,
        }


def register_web_tools(registry):
    tools = RAHLWebTools()

    registry.register(
        "web_search",
        "Search the public internet and return relevant result titles and URLs.",
        tools.web_search,
        permission="read",
    )

    registry.register(
        "open_web_page",
        "Open a public HTTP/HTTPS webpage and extract readable text.",
        tools.open_web_page,
        permission="read",
    )

    return tools
