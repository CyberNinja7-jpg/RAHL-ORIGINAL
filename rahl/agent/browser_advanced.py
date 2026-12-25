"""Additive advanced browser operations for RAHL."""
from pathlib import Path
import time
import re

class RAHLAdvancedBrowser:
    def __init__(self, browser):
        self.browser = browser
        self.download_directory = browser.data_directory / "browser_downloads"
        self.download_directory.mkdir(parents=True, exist_ok=True)

    def tabs(self):
        def op(page):
            return {
                "status": "success",
                "tabs": [
                    {"index": i, "url": p.url, "title": p.title(),
                     "active": p == page}
                    for i, p in enumerate(page.context.pages)
                ]
            }
        return self.browser._run_browser(None, op)

    def new_tab(self, url):
        # Validate before allocating a browser page.
        # Rejected destinations must never create a tab.
        validated_url = self.browser._validate_url(url)

        def op(page):
            target = page.context.new_page()

            try:
                # Every page receives the same request validation policy.
                self.browser._attach_security(target)

                target.goto(
                    validated_url,
                    wait_until="domcontentloaded",
                    timeout=30000
                )

                self.browser._active_page = target

                return {
                    "status": "opened",
                    "url": target.url,
                    "title": target.title(),
                    "active": True,
                    "tab_count": len(page.context.pages)
                }

            except Exception:
                # Do not leave an unused or failed tab behind.
                try:
                    target.close()
                except Exception:
                    pass
                raise

        return self.browser._run_browser(None, op)

    def select_tab(self, index):
        index = int(index)

        def op(page):
            pages = [
                item for item in page.context.pages
                if not item.is_closed()
            ]

            if index < 0 or index >= len(pages):
                raise ValueError("Tab index does not exist.")

            selected = pages[index]
            self.browser._active_page = selected

            return {
                "status": "selected",
                "index": index,
                "url": selected.url,
                "title": selected.title(),
                "tab_count": len(pages),
            }

        return self.browser._run_browser(None, op)

    def close_tab(self, index):
        index = int(index)

        def op(page):
            pages = [
                item for item in page.context.pages
                if not item.is_closed()
            ]

            if index < 0 or index >= len(pages):
                raise ValueError("Tab index does not exist.")

            if len(pages) <= 1:
                raise ValueError("Cannot close the last browser tab.")

            target = pages[index]
            was_active = target == self.browser._active_page
            target.close()

            remaining = [
                item for item in page.context.pages
                if not item.is_closed()
            ]

            if was_active:
                self.browser._active_page = remaining[-1]

            selected = self.browser._active_page

            return {
                "status": "closed",
                "closed_index": index,
                "active_url": selected.url,
                "tab_count": len(remaining),
            }

        return self.browser._run_browser(None, op)

    def navigation(self, direction):
        if direction not in {"back", "forward", "reload"}:
            raise ValueError("Direction must be back, forward or reload.")
        def op(page):
            if direction == "back":
                page.go_back(wait_until="domcontentloaded", timeout=20000)
            elif direction == "forward":
                page.go_forward(wait_until="domcontentloaded", timeout=20000)
            else:
                page.reload(wait_until="domcontentloaded", timeout=30000)
            return {"status": "success", "direction": direction,
                    "url": page.url, "title": page.title()}
        return self.browser._run_browser(None, op)

    def scroll(self, direction="down", amount=700):
        if direction not in {"up", "down", "top", "bottom"}:
            raise ValueError("Invalid scroll direction.")
        amount = max(100, min(int(amount), 3000))
        def op(page):
            if direction == "top":
                page.evaluate("window.scrollTo(0,0)")
            elif direction == "bottom":
                page.evaluate("window.scrollTo(0,document.body.scrollHeight)")
            else:
                delta = amount if direction == "down" else -amount
                page.evaluate("(n) => window.scrollBy(0,n)", delta)
            return {"status": "scrolled", "direction": direction,
                    "url": page.url}
        return self.browser._run_browser(None, op)

    def select(self, selector, value):
        if not selector or not isinstance(value, str):
            raise ValueError("A selector and text value are required.")
        def op(page):
            result = page.locator(selector).first.select_option(
                label=value, timeout=10000)
            return {"status": "selected", "selector": selector,
                    "selected": result, "url": page.url}
        return self.browser._run_browser(None, op)

    def wait_for(self, selector=None, state="visible", timeout=15000):
        if state not in {"visible", "hidden", "attached", "detached"}:
            raise ValueError("Unsupported wait state.")
        timeout = max(1000, min(int(timeout), 30000))
        def op(page):
            if selector:
                page.locator(selector).first.wait_for(
                    state=state, timeout=timeout)
            else:
                page.wait_for_load_state("domcontentloaded", timeout=timeout)
                page.wait_for_timeout(500)
            return {"status": "ready", "url": page.url,
                    "selector": selector, "state": state}
        return self.browser._run_browser(None, op)

    def download(self, selector):
        if not isinstance(selector, str) or not selector.strip():
            raise ValueError("A download link selector is required.")

        def op(page):
            with page.expect_download(timeout=30000) as info:
                page.locator(selector).first.click(timeout=10000)

            download = info.value
            raw_name = Path(download.suggested_filename).name
            name = re.sub(r"[^A-Za-z0-9._ -]", "_", raw_name).strip(" .")

            if not name or name in {".", ".."}:
                raise ValueError("Unsafe download filename.")

            root = self.download_directory.resolve()
            temporary = root / f".rahl_{time.time_ns()}.part"

            try:
                download.save_as(str(temporary))

                if not temporary.is_file():
                    raise RuntimeError("Download file was not created.")

                # Enforce a post-download storage limit and remove oversized files.
                if temporary.stat().st_size > 50 * 1024 * 1024:
                    raise ValueError("Download exceeds the 50 MB safety limit.")

                destination = root / name
                if destination.exists():
                    destination = root / f"{time.time_ns()}_{name}"

                if destination.resolve().parent != root:
                    raise ValueError("Unsafe download destination.")

                temporary.replace(destination)

            except Exception:
                temporary.unlink(missing_ok=True)
                raise

            return {
                "status": "downloaded",
                "filename": destination.name,
                "path": str(destination),
                "size_bytes": destination.stat().st_size,
                "url": page.url,
            }

        return self.browser._run_browser(None, op)

    def upload(self, selector, file_path):
        if not isinstance(selector, str) or not selector.strip():
            raise ValueError("A valid upload selector is required.")

        path = Path(file_path).expanduser().resolve()

        if not path.is_file():
            raise ValueError("Upload file does not exist.")

        if path.stat().st_size > 20 * 1024 * 1024:
            raise ValueError("Upload exceeds 20 MB safety limit.")

        def op(page):
            page.locator(selector).first.set_input_files(
                str(path), timeout=15000
            )

            return {
                "status": "file_selected_not_submitted",
                "filename": path.name,
                "size_bytes": path.stat().st_size,
                "selector": selector,
                "message": "The form was not submitted.",
            }

        return self.browser._run_browser(None, op)

def register_advanced_browser_tools(registry, browser):
    advanced = RAHLAdvancedBrowser(browser)
    registrations = [
        ("browser_tabs", "List tabs in the active browser context.", advanced.tabs, "read", False),
        ("browser_new_tab", "Open a validated website in a new browser tab.", advanced.new_tab, "read", False),
        ("browser_select_tab", "Select an existing browser tab.", advanced.select_tab, "read", False),
        ("browser_close_tab", "Close a browser tab without closing the last tab.", advanced.close_tab, "write", True),
        ("browser_back_forward_reload", "Navigate browser history or reload the page.", advanced.navigation, "read", False),
        ("browser_scroll", "Scroll the current browser page.", advanced.scroll, "read", False),
        ("browser_select_option", "Select a dropdown option; requires approval.", advanced.select, "write", True),
        ("browser_wait_for", "Wait for a page or element state.", advanced.wait_for, "read", False),
        ("browser_download", "Download a file from a website; requires approval.", advanced.download, "write", True),
        ("browser_upload", "Select a local file for upload; requires approval.", advanced.upload, "write", True),
    ]
    for name, description, handler, permission, approval in registrations:
        registry.register(name=name, description=description,
                          handler=handler, permission=permission,
                          requires_approval=approval)
    return advanced
