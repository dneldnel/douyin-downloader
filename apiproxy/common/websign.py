from collections.abc import Mapping
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from py_mini_racer import MiniRacer

from apiproxy.common import abogus


DETAIL_URL = "https://www.douyin.com/aweme/v1/web/aweme/detail/"
JS_FILE = Path(__file__).with_name("secsdk_websign.js")
REQUIRED_QUERY_PARAMS = ("uifid", "timestamp", "x-secsdk-web-signature")


class ArgusSecurityError(RuntimeError):
    """Raised when Douyin's ArgusSecurityPlugin rejects a request with HTTP 403."""


_RUNTIME_SHIM = r"""
var window = this;
var globalThis = this;
var self = this;
var SDKRuntime = {
  module: {},
  global: {},
  require: function(k) { return this.module[k] || this.global[k]; },
  registToGlobal: function(k, v) { this.global[k] = v; },
  registToModule: function(k, v) { this.module[k] = v; }
};
function registToGlobal(k, v) { SDKRuntime.global[k] = v; }
function registToModule(k, v) { SDKRuntime.module[k] = v; }
function use(k) { return SDKRuntime.require(k); }
var document = { cookie: "", addEventListener: function() {} };
var location = {
  href: "https://www.douyin.com/",
  host: "www.douyin.com",
  hostname: "www.douyin.com",
  protocol: "https:"
};
var navigator = { userAgent: "" };
var localStorage = { getItem: function() { return null; }, setItem: function() {} };
var sessionStorage = { getItem: function() { return null; }, setItem: function() {} };
var console = { log: function() {}, warn: function() {}, error: function() {} };

function _encodeFormComponent(str) {
  return encodeURIComponent(String(str)).replace(/[!'()~]|%20/g, function(ch) {
    if (ch === "%20") return "+";
    return "%" + ch.charCodeAt(0).toString(16).toUpperCase();
  });
}

function URLSearchParams(init) {
  this._pairs = [];
  if (typeof init === "string") {
    var s = init.charAt(0) === "?" ? init.slice(1) : init;
    if (s) {
      var parts = s.split("&");
      for (var i = 0; i < parts.length; i++) {
        if (!parts[i]) continue;
        var eq = parts[i].indexOf("=");
        var k = eq >= 0 ? parts[i].slice(0, eq) : parts[i];
        var v = eq >= 0 ? parts[i].slice(eq + 1) : "";
        this._pairs.push([
          decodeURIComponent(k.replace(/\+/g, " ")),
          decodeURIComponent(v.replace(/\+/g, " "))
        ]);
      }
    }
  } else if (init instanceof URLSearchParams) {
    this._pairs = init._pairs.map(function(p) { return [p[0], p[1]]; });
  } else if (Array.isArray(init)) {
    for (var j = 0; j < init.length; j++) {
      this._pairs.push([String(init[j][0]), String(init[j][1])]);
    }
  } else if (init && typeof init === "object") {
    var keys = Object.keys(init);
    for (var m = 0; m < keys.length; m++) {
      this._pairs.push([keys[m], String(init[keys[m]])]);
    }
  }
}
URLSearchParams.prototype.append = function(k, v) {
  this._pairs.push([String(k), String(v)]);
};
URLSearchParams.prototype.set = function(k, v) {
  k = String(k);
  v = String(v);
  var found = false;
  var out = [];
  for (var i = 0; i < this._pairs.length; i++) {
    if (this._pairs[i][0] === k) {
      if (!found) {
        out.push([k, v]);
        found = true;
      }
    } else {
      out.push(this._pairs[i]);
    }
  }
  if (!found) out.push([k, v]);
  this._pairs = out;
};
URLSearchParams.prototype.get = function(k) {
  k = String(k);
  for (var i = 0; i < this._pairs.length; i++) {
    if (this._pairs[i][0] === k) return this._pairs[i][1];
  }
  return null;
};
URLSearchParams.prototype.getAll = function(k) {
  k = String(k);
  var out = [];
  for (var i = 0; i < this._pairs.length; i++) {
    if (this._pairs[i][0] === k) out.push(this._pairs[i][1]);
  }
  return out;
};
URLSearchParams.prototype.has = function(k) {
  return this.get(k) !== null;
};
URLSearchParams.prototype.delete = function(k) {
  k = String(k);
  this._pairs = this._pairs.filter(function(p) { return p[0] !== k; });
};
URLSearchParams.prototype.sort = function() {
  this._pairs.sort(function(a, b) {
    return a[0] < b[0] ? -1 : (a[0] > b[0] ? 1 : 0);
  });
};
URLSearchParams.prototype.forEach = function(cb, thisArg) {
  for (var i = 0; i < this._pairs.length; i++) {
    cb.call(thisArg, this._pairs[i][1], this._pairs[i][0], this);
  }
};
URLSearchParams.prototype.entries = function() {
  return this._pairs.map(function(p) { return [p[0], p[1]]; })[Symbol.iterator]();
};
URLSearchParams.prototype.keys = function() {
  return this._pairs.map(function(p) { return p[0]; })[Symbol.iterator]();
};
URLSearchParams.prototype.values = function() {
  return this._pairs.map(function(p) { return p[1]; })[Symbol.iterator]();
};
URLSearchParams.prototype[Symbol.iterator] = function() {
  return this.entries();
};
URLSearchParams.prototype.toString = function() {
  return this._pairs.map(function(p) {
    return _encodeFormComponent(p[0]) + "=" + _encodeFormComponent(p[1]);
  }).join("&");
};

function URL(urlStr, base) {
  var s = String(urlStr);
  if (base && !/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(s)) {
    var b = new URL(base);
    s = s.charAt(0) === "/" ? b.origin + s : b.origin + "/" + s;
  }
  var m = s.match(/^([a-zA-Z][a-zA-Z0-9+.-]*:)\/\/([^\/?#]+)([^?#]*)(\?[^#]*)?(#.*)?$/);
  if (!m) throw new TypeError("Invalid URL: " + s);
  this.protocol = m[1];
  this.host = m[2];
  var colon = m[2].lastIndexOf(":");
  this.hostname = colon >= 0 ? m[2].slice(0, colon) : m[2];
  this.port = colon >= 0 ? m[2].slice(colon + 1) : "";
  this.origin = this.protocol + "//" + this.host;
  this.pathname = m[3] || "/";
  this.hash = m[5] || "";
  this.searchParams = new URLSearchParams(m[4] || "");
}
Object.defineProperty(URL.prototype, "search", {
  get: function() {
    var q = this.searchParams.toString();
    return q ? "?" + q : "";
  },
  set: function(v) {
    this.searchParams = new URLSearchParams(v);
  }
});
Object.defineProperty(URL.prototype, "href", {
  get: function() {
    return this.origin + this.pathname + this.search + this.hash;
  }
});
URL.prototype.toString = function() {
  return this.href;
};
"""

_SIGN_HELPER = r"""
function _signDouyinWebUrl(url, cookieStr, userAgent) {
  document.cookie = cookieStr;
  navigator.userAgent = userAgent;
  var fn = SDKRuntime.require("webSignUrl");
  if (typeof fn !== "function") {
    throw new Error("webSignUrl is not registered");
  }
  return fn(url);
}
"""


def parse_cookies(cookie_header: str) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for pair in (cookie_header or "").split(";"):
        item = pair.strip()
        if not item or "=" not in item:
            continue
        key, value = item.split("=", 1)
        cookies[key.strip()] = value
    return cookies


def has_uifid(cookies: Mapping[str, str]) -> bool:
    return bool(cookies.get("UIFID") or cookies.get("UIFID_TEMP"))


def _uifid_cookie_string(cookies: Mapping[str, str]) -> str:
    pairs = [
        f"{key}={cookies[key]}"
        for key in ("UIFID", "UIFID_TEMP")
        if cookies.get(key)
    ]
    if not pairs:
        raise ValueError("Cookie 缺少 UIFID 或 UIFID_TEMP，无法生成 webSign 签名")
    return "; ".join(pairs)


def sign_url(
    url: str,
    cookies: Mapping[str, str],
    user_agent: str = abogus.USER_AGENT,
) -> str:
    cookie_str = _uifid_cookie_string(cookies)
    context = MiniRacer()
    try:
        context.eval(_RUNTIME_SHIM)
        context.eval(JS_FILE.read_text(encoding="utf-8"))
        context.eval(_SIGN_HELPER)
        result = context.call("_signDouyinWebUrl", url, cookie_str, user_agent)
    finally:
        if hasattr(context, "close"):
            context.close()

    signed_url = result.get("url") if isinstance(result, dict) else None
    if not isinstance(signed_url, str) or not signed_url:
        raise RuntimeError("webSignUrl 未返回有效的签名 URL")

    query = parse_qs(urlparse(signed_url).query)
    missing = [key for key in REQUIRED_QUERY_PARAMS if not query.get(key)]
    if missing:
        raise RuntimeError(f"webSignUrl 缺少签名参数：{', '.join(missing)}")
    return signed_url


def sign_url_if_available(
    url: str,
    cookie_header: str,
    user_agent: str = abogus.USER_AGENT,
) -> str:
    cookies = parse_cookies(cookie_header)
    if not has_uifid(cookies):
        return url
    return sign_url(url, cookies, user_agent=user_agent)


def build_detail_url(
    aweme_id: str,
    cookie_header: str,
    user_agent: str = abogus.USER_AGENT,
    require_uifid: bool = False,
) -> str:
    cookies = parse_cookies(cookie_header)
    if require_uifid and not has_uifid(cookies):
        raise ValueError("Cookie 缺少 UIFID 或 UIFID_TEMP，请先登录抖音并重新导出配置")
    params = {
        "aweme_id": str(aweme_id),
        "device_platform": "webapp",
        "aid": "6383",
        "channel": "channel_pc_web",
        "pc_client_type": "1",
        "version_code": "170400",
        "version_name": "17.4.0",
        "cookie_enabled": "true",
        "platform": "PC",
        "downlink": "10",
    }
    if cookies.get("msToken"):
        params["msToken"] = cookies["msToken"]
    params["a_bogus"] = abogus.sign(params)
    raw_url = f"{DETAIL_URL}?{urlencode(params)}"
    if require_uifid:
        return sign_url(raw_url, cookies, user_agent=user_agent)
    return sign_url_if_available(raw_url, cookie_header, user_agent=user_agent)


def raise_for_argus_block(response: object) -> None:
    status_code = getattr(response, "status_code", None)
    text = getattr(response, "text", "") or ""
    if status_code == 403 and "ArgusSecurityPlugin" in text:
        detail = text.strip().replace("\n", " ")[:160]
        raise ArgusSecurityError(
            f"抖音接口被 ArgusSecurityPlugin 拦截 (HTTP 403: {detail})；"
            "请确认 Cookie 包含有效的 UIFID 或 UIFID_TEMP"
        )
