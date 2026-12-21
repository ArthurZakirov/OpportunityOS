"""Observe visible UI only, without accessing challenge internals."""

import re

PATTERN = re.compile(
    r"verify (?:that )?you are human|device check|captcha (?:verification )?(?:failed|error|expired)|"
    r"complete the (?:re)?captcha|sicherheitsüberprüfung|ich bin kein roboter|"
    r"bestätigen sie, dass sie ein mensch sind|robot verification|security check required",
    re.I,
)


async def challenged(page):
    if await page.locator(
        'iframe[title*="challenge" i]:visible,iframe[title*="device check" i]:visible,'
        'iframe[title*="captcha" i]:visible,[role=alert]:visible:has-text("captcha")'
    ).count():
        return True
    return bool(PATTERN.search(await page.locator("body").inner_text(timeout=3000)))
