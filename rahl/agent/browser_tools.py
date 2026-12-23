from pathlib import Path
from threading import Thread, Event, RLock, current_thread
from queue import Queue
from concurrent.futures import Future
from urllib.parse import urlparse
import atexit
import time

from playwright.sync_api import sync_playwright


class RAHLBrowserTools:

    def __init__(self, data_directory, web_tools):
        self.data_directory = Path(data_directory)
        self.web_tools = web_tools

        self.screenshot_directory = (
            self.data_directory / "browser_screenshots"
        )
        self.profile_directory = (
            self.data_directory / "browser_profile"
        )

        self.screenshot_directory.mkdir(parents=True, exist_ok=True)
        self.profile_directory.mkdir(parents=True, exist_ok=True)

        self.lock = RLock()
        self.last_url = None

        self._queue = None
        self._thread = None
        self._ready = None
        self._startup_error = None
        self._active = False
        self._closing = False
        self._active_page = None

        atexit.register(self.shutdown)

    def _validate_url(self, url):
        if not isinstance(url, str) or not url.strip():
            raise ValueError("A website URL is required.")

        validated = self.web_tools.validate_url(url.strip())

        if not validated:
            raise ValueError("Website URL validation failed.")

        parsed = urlparse(validated)

        if parsed.scheme not in ("http", "https"):
            raise ValueError("Only HTTP and HTTPS websites are allowed.")

        return validated

    def _attach_security(self, page):

        def guard_request(route):
            request_url = route.request.url

            if request_url.startswith(("data:", "blob:", "about:")):
                route.continue_()
                return

            try:
                self._validate_url(request_url)
                route.continue_()
            except Exception:
                route.abort()

        page.route("**/*", guard_request)

    def _worker(self):

        playwright = None
        context = None
        page = None

        try:
            playwright = sync_playwright().start()

            context = playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.profile_directory),
                channel="chrome",
                headless=False,
                accept_downloads=True,
                viewport={"width": 1440, "height": 1000},
                args=["--disable-dev-shm-usage"]
            )

            page = context.pages[0] if context.pages else context.new_page()
            self._attach_security(page)
            self._active_page = page

            self._active = True
            self._ready.set()

            while True:
                item = self._queue.get()

                if item is None:
                    break

                future, url, operation = item

                if future.cancelled():
                    continue

                try:
                    if context is None or context.pages == []:
                        context = playwright.chromium.launch_persistent_context(
                            user_data_dir=str(self.profile_directory),
                            channel="chrome",
                            headless=False,
                            accept_downloads=True,
                            viewport={"width": 1440, "height": 1000},
                            args=["--disable-dev-shm-usage"]
                        )
                        page = context.pages[0] if context.pages else context.new_page()
                        self._attach_security(page)
                        self._active_page = page

                    # Prefer the selected tab, falling back to a live page.
                    selected = self._active_page
                    if selected is not None and not selected.is_closed():
                        page = selected
                    elif page is None or page.is_closed():
                        live_pages = [
                            item for item in context.pages
                            if not item.is_closed()
                        ]
                        page = live_pages[-1] if live_pages else context.new_page()
                        self._attach_security(page)
                        self._active_page = page

                    if url:
                        validated = self._validate_url(url)

                        if page.url != validated:
                            page.goto(
                                validated,
                                wait_until="domcontentloaded",
                                timeout=30000
                            )

                    result = operation(page)

                    self.last_url = page.url
                    future.set_result(result)

                except Exception as exc:
                    future.set_exception(exc)

        except Exception as exc:
            self._startup_error = exc

            if self._ready:
                self._ready.set()

        finally:
            self._active = False

            try:
                if context:
                    context.close()
            except Exception:
                pass

            try:
                if playwright:
                    playwright.stop()
            except Exception:
                pass

    def _ensure_worker(self):

        with self.lock:

            if self._closing:
                raise RuntimeError("Browser session is shutting down.")

            if self._thread and self._thread.is_alive():
                return

            self._queue = Queue()
            self._ready = Event()
            self._startup_error = None

            self._thread = Thread(
                target=self._worker,
                name="RAHL-Persistent-Browser",
                daemon=True
            )

            self._thread.start()

            if not self._ready.wait(timeout=45):
                raise TimeoutError("Browser session startup timed out.")

            if self._startup_error:
                raise RuntimeError(
                    f"Browser startup failed: {self._startup_error}"
                )

    def _run_browser(self, url, operation):
        future = Future()

        # Worker validation and queue insertion are atomic against shutdown.
        with self.lock:
            self._ensure_worker()

            if self._closing or self._queue is None:
                raise RuntimeError("Browser session is shutting down.")

            queue = self._queue
            queue.put((future, url, operation))

        return future.result(timeout=60)

    def browser_open(self, url):

        def operation(page):
            return {
                "status": "opened",
                "url": page.url,
                "title": page.title(),
                "message": "Persistent browser page opened."
            }

        return self._run_browser(url, operation)

    def browser_navigate(self, url):

        def operation(page):
            return {
                "status": "navigated",
                "url": page.url,
                "title": page.title(),
                "message": "Navigation completed in the existing session."
            }

        return self._run_browser(url, operation)

    def browser_session_status(self):

        def operation(page):
            return {
                "status": "active",
                "url": page.url,
                "title": page.title(),
                "session_active": True,
                "persistent_profile": True,
                "message": "RAHL browser session is active."
            }

        return self._run_browser(None, operation)

    def browser_screenshot(self, url=None):

        def operation(page):

            filename = f"rahl_{time.time_ns()}.png"
            path = self.screenshot_directory / filename

            page.screenshot(
                path=str(path),
                full_page=True,
                animations="disabled"
            )

            return {
                "status": "success",
                "url": page.url,
                "screenshot": str(path),
                "message": "Full-page screenshot saved."
            }

        return self._run_browser(url, operation)

    def browser_inspect(self, url=None):

        def operation(page):

            elements = page.locator(
                "a, button, input, textarea, select"
            ).evaluate_all("""
                elements => elements.slice(0, 100).map(el => ({
                    tag: el.tagName.toLowerCase(),
                    type: el.type || null,
                    text: (el.innerText || el.value ||
                        el.getAttribute('aria-label') || '')
                        .trim().slice(0, 200),
                    name: el.getAttribute('name'),
                    id: el.id || null,
                    placeholder: el.getAttribute('placeholder'),
                    href: el.href || null,
                    disabled: !!el.disabled
                }))
            """)

            return {
                "status": "success",
                "url": page.url,
                "title": page.title(),
                "text": page.locator("body").inner_text()[:12000],
                "interactive_elements": elements
            }

        return self._run_browser(url, operation)

    def browser_click(self, selector, url=None):

        if not selector or not isinstance(selector, str):
            raise ValueError("A valid CSS selector is required.")

        def operation(page):
            page.locator(selector).first.click(timeout=10000)

            return {
                "status": "clicked",
                "url": page.url,
                "selector": selector,
                "message": "Element clicked in persistent session."
            }

        return self._run_browser(url, operation)

    def browser_fill(self, selector, value, url=None):

        if not selector or not isinstance(selector, str):
            raise ValueError("A valid CSS selector is required.")

        if not isinstance(value, str):
            raise ValueError("Form value must be text.")

        def operation(page):
            page.locator(selector).first.fill(value, timeout=10000)

            return {
                "status": "filled",
                "url": page.url,
                "selector": selector,
                "message": "Field filled. Not submitted."
            }

        return self._run_browser(url, operation)

    def browser_close(self):
        with self.lock:
            active = bool(self._thread and self._thread.is_alive())
        if not active:
            return {
                "status": "already_closed",
                "message": "No active browser session."
            }
        self.shutdown()
        return {
            "status": "closed",
            "message": "Browser worker and persistent context were shut down."
        }

    def shutdown(self):
        """Stop the browser worker without losing a live thread reference."""

        with self.lock:
            thread = self._thread
            queue = self._queue

            if thread is None:
                self._active = False
                self._closing = False
                return {"status": "already_closed"}

            if thread is current_thread():
                raise RuntimeError(
                    "Browser worker cannot join itself."
                )

            self._closing = True

            if thread.is_alive() and queue is not None:
                queue.put(None)

        if thread.is_alive():
            thread.join(timeout=30)

        if thread.is_alive():
            raise TimeoutError(
                "Browser worker did not terminate within 30 seconds. "
                "Its thread and queue references have been preserved. "
                "Retry shutdown."
            )

        with self.lock:
            if self._thread is thread:
                self._thread = None
                self._queue = None
                self._ready = None
                self._startup_error = None

            self._active = False
            self._closing = False

        return {
            "status": "closed",
            "message": "Browser worker terminated successfully."
        }


def register_browser_tools(registry, data_directory, web_tools):

    browser = RAHLBrowserTools(data_directory, web_tools)

    registry.register(
        name="browser_open",
        description="Open a website in RAHL's persistent browser session.",
        handler=browser.browser_open,
        permission="read"
    )

    registry.register(
        name="browser_navigate",
        description="Navigate to another website in the existing browser session.",
        handler=browser.browser_navigate,
        permission="read"
    )

    registry.register(
        name="browser_session_status",
        description="Check the current persistent browser session.",
        handler=browser.browser_session_status,
        permission="read"
    )

    registry.register(
        name="browser_screenshot",
        description="Capture a screenshot of the current browser page.",
        handler=browser.browser_screenshot,
        permission="read"
    )

    registry.register(
        name="browser_inspect",
        description="Inspect the current website and its interactive elements.",
        handler=browser.browser_inspect,
        permission="read"
    )

    registry.register(
        name="browser_click",
        description="Click a website element. Requires human approval.",
        handler=browser.browser_click,
        permission="write",
        requires_approval=True
    )

    registry.register(
        name="browser_fill",
        description="Fill a website form field. Requires human approval.",
        handler=browser.browser_fill,
        permission="write",
        requires_approval=True
    )

    registry.register(
        name="browser_close",
        description="Close the current persistent browser context.",
        handler=browser.browser_close,
        permission="read"
    )

    return browser
