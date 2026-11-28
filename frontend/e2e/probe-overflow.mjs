// Debug helper: node e2e/probe-overflow.mjs <path> <width>
// Lists elements that extend past the viewport and are NOT clipped by a scrolling/hidden ancestor.
import { chromium } from "@playwright/test";

const [path = "/", width = "1440"] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: Number(width), height: 900 } });
await page.goto("http://localhost:5173/login");
await page.evaluate(() => localStorage.setItem("specruby.demo.session", "u-owner"));
await page.goto(`http://localhost:5173/${path.replace(/^\/+/, "")}`);
await page.waitForTimeout(2500);
const result = await page.evaluate(() => {
  const vw = window.innerWidth;
  const clipped = (el) => {
    for (let p = el.parentElement; p; p = p.parentElement) {
      const o = getComputedStyle(p).overflowX;
      if (o === "auto" || o === "scroll" || o === "hidden" || o === "clip") return true;
    }
    return false;
  };
  const spilling = [...document.querySelectorAll("body, body *")]
    .filter((el) => el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX === "visible" && el.clientWidth > 0)
    .slice(0, 8)
    .map((el) => `${el.tagName.toLowerCase()} [${String(el.className).slice(0, 70)}] client=${el.clientWidth} scroll=${el.scrollWidth}`);
  return {
    spilling,
    overflow: document.documentElement.scrollWidth - vw,
    offenders: [...document.querySelectorAll("body *")]
      .filter((el) => el.getBoundingClientRect().right > vw + 1 && !clipped(el))
      .slice(0, 8)
      .map((el) => `${el.tagName.toLowerCase()} [${String(el.className).slice(0, 90)}] right=${Math.round(el.getBoundingClientRect().right)} w=${Math.round(el.getBoundingClientRect().width)}`),
  };
});
console.log(JSON.stringify(result, null, 1));
await browser.close();
