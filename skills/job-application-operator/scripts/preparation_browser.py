"""One process-local browser. No external control socket or signed-in profile."""
import asyncio
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from application_pool import manual_host, posting


class AccountHandoff(ValueError):
    """An account boundary must be resolved outside preparation."""


class PreparationBrowser:
    def __init__(self, browser, slots):
        self.browser = browser
        self.slots = asyncio.Semaphore(slots)
        self.pages = {}
        self.portals = set()
        self.login_required = set()
        self.loop = asyncio.get_running_loop()

    @classmethod
    @asynccontextmanager
    async def launch(cls, executable, slots):
        from playwright.async_api import async_playwright

        if slots < 1:
            raise ValueError("positive slot count required")
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=executable, headless=True)
            try:
                yield cls(browser, slots)
            finally:
                await browser.close()

    @asynccontextmanager
    async def exclusive_portal(self, portal):
        """One coordinator per ledger. Never wait for another login or take over."""
        key = portal.strip().lower().rstrip(".")
        if not key or key in self.portals:
            raise ValueError("portal unavailable")
        self.portals.add(key)
        try:
            yield
        finally:
            self.portals.remove(key)

    def verify(self, job, page):
        if (self.pages.get(job["id"]) != (job["claim"], page)
                or page.is_closed() or page.context.pages != [page]
                or page.url != job["url"]):
            raise ValueError("page or claim mismatch")

    @asynccontextmanager
    async def pinned(self, job):
        url = job["url"]
        posting(url)
        if manual_host(url) or job.get("manual") or job.get("tab") or not job["claim"]:
            raise ValueError("manual handoff")
        async with self.slots:
            key = job["id"]
            if key in self.pages:
                raise ValueError("job already pinned")
            self.pages[key] = None
            try:
                ctx = await self.browser.new_context(
                    accept_downloads=False, permissions=[], service_workers="block",
                    java_script_enabled=False,
                )
                try:
                    page = await ctx.new_page()
                    self.pages[key] = (job["claim"], page)
                    used = False

                    async def restrict(route):
                        nonlocal used
                        req = route.request
                        if (not used and req.method == "GET" and req.url == url
                                and req.is_navigation_request() and req.frame == page.main_frame
                                and not req.redirected_from and not manual_host(req.url)):
                            used = True
                            # Browser redirects bypass route handlers. Fetch without following.
                            response = await route.fetch(max_redirects=0, timeout=25000)
                            if response.status == 200 and "text/html" in response.headers.get("content-type", ""):
                                await route.fulfill(status=200, content_type="text/html", body=await response.body())
                                return
                        await route.abort()

                    await ctx.route("**/*", restrict)
                    yield page
                finally:
                    await ctx.close()
            finally:
                del self.pages[key]

    async def inspect(self, job):
        host = urlsplit(job["url"]).hostname
        if host in self.login_required or host in self.portals:
            raise AccountHandoff
        async with self.pinned(job) as page:
            await page.goto(job["url"], wait_until="domcontentloaded", timeout=30000)
            self.verify(job, page)
            if await page.locator('input[type=password],input[autocomplete=one-time-code]').count():
                self.login_required.add(host)
                raise AccountHandoff
            text = await page.locator("body").inner_text(timeout=10000)
            self.verify(job, page)
            return text[:24000]

    def read(self, job):
        task = asyncio.run_coroutine_threadsafe(self.inspect(job), self.loop)
        try:
            return task.result(timeout=60)
        except TimeoutError:
            task.cancel()
            raise
