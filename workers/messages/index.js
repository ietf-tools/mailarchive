import Mustache from 'mustache'
import template from './templates/message-detail.html'

// Match Django's html.escape: encode only &, <, >, ", ' — not / or =
Mustache.escape = (text) => String(text)
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')
  .replace(/'/g, '&#x27;')

// Seconds a response may be cached at the edge and in browsers. Nothing
// purges these responses: a rewritten or deleted R2 object reaches readers
// within this time. Keep in step with MESSAGE_CACHE_MAX_AGE in Django's settings.
const CACHE_TTL = 300

// caches.default also holds the zone's cached origin responses, under the real
// URLs and with the Cache Rule's TTL. Keys under a path no rule matches and no
// request fetches keep the two apart.
const CACHE_KEY_PREFIX = '/__worker-cache'

/**
 * Main worker entry point
 */
export default {
  async fetch (request, env, ctx) {
    try {
      const { pathname } = new URL(request.url)

      if (!isMessagePath(pathname)) {
        return proxyToOrigin(request, env)
      }

      // Checked before the cache, so a logged-in reader never gets a cached anonymous page
      if (isAuthenticated(request)) {
        return proxyToOrigin(request, env, 'authenticated')
      }

      const parsed = parseMessageUrl(pathname)
      if (!parsed) {
        return proxyToOrigin(request, env, 'invalid-url')
      }

      if (request.method !== 'GET' && request.method !== 'HEAD') {
        return proxyToOrigin(request, env, 'method')
      }

      const cache = caches.default
      const cacheKey = new Request(new URL(CACHE_KEY_PREFIX + canonicalPath(parsed), request.url))
      const cached = await cache.match(cacheKey)
      if (cached) {
        const response = new Response(cached.body, cached)
        response.headers.set('X-Worker-Cache', 'HIT')
        return response
      }

      let response
      try {
        response = await renderFromR2(parsed, env)
      } catch (error) {
        console.error('Error serving from R2:', error.message)
        return proxyToOrigin(request, env, 'r2-error')
      }
      if (!response) {
        return proxyToOrigin(request, env, 'r2-miss')
      }

      ctx.waitUntil(cache.put(cacheKey, response.clone()).catch((error) => {
        console.error('Error writing to cache:', error.message)
      }))
      response.headers.set('X-Worker-Cache', 'MISS')
      return response
    } catch (error) {
      console.error('Worker error:', error.message)
      return proxyToOrigin(request, env, 'worker-error')
    }
  },
}

function isMessagePath (pathname) {
  return pathname.startsWith('/arch/msg/') || pathname.startsWith('/arch/ajax/msg/')
}

/**
 * The one path each message response is cached under, after CACHE_KEY_PREFIX. The
 * rendering ignores the query string and the trailing slash, so neither may split
 * or bust the cache.
 */
function canonicalPath ({ list, hashcode, type }) {
  switch (type) {
    case 'ajax':
      return `/arch/ajax/msg/${list}/${hashcode}/`
    case 'download':
      return `/arch/msg/${list}/${hashcode}/download/`
    default:
      return `/arch/msg/${list}/${hashcode}/`
  }
}

/**
 * Build the response for a parsed message URL from R2, or null if its object is missing
 */
async function renderFromR2 ({ list, hashcode, type }, env) {
  const r2Key = `${list}/${hashcode}`
  const headers = {
    'Cache-Control': `public, max-age=${CACHE_TTL}`,
    'X-Served-By': 'cloudflare-worker-r2',
  }

  if (type === 'download') {
    const blob = await env.RAW_MESSAGES.get(r2Key)
    if (!blob) return null
    return new Response(blob.body, {
      status: 200,
      headers: {
        ...headers,
        'Content-Type': 'message/rfc822',
        'Content-Disposition': `attachment; filename="${list}_${hashcode}.eml"`,
      },
    })
  }

  const messageJson = await env.MESSAGES.get(r2Key)
  if (!messageJson) return null
  const data = JSON.parse(await messageJson.text())
  const html = type === 'ajax' ? renderAjaxFragment(data) : renderTemplate(template, data, list)
  return new Response(html, {
    status: 200,
    headers: { ...headers, 'Content-Type': 'text/html; charset=utf-8' },
  })
}

/**
 * Check if request is authenticated
 */
function isAuthenticated (request) {
  const cookies = request.headers.get('Cookie') || ''
  return /(?:^|;\s*)sessionid=/.test(cookies)
}

/**
 * Parse message URL to extract list name, hashcode, and request type.
 * Returns { list, hashcode, type } where type is 'full' | 'ajax' | 'download',
 * or null if the URL doesn't match any handled pattern.
 */
function parseMessageUrl (pathname) {
  let match

  // Ajax fragment: /arch/ajax/msg/{list}/{hash}/
  match = pathname.match(/^\/arch\/ajax\/msg\/([^/]+)\/([^/]+)\/?$/)
  if (match) {
    const [, list, hashcode] = match
    if (!/^[A-Za-z0-9_-]{27}$/.test(hashcode)) return null
    return { list, hashcode, type: 'ajax' }
  }

  // Download: /arch/msg/{list}/{hash}/download/
  match = pathname.match(/^\/arch\/msg\/([^/]+)\/([^/]+)\/download\/?$/)
  if (match) {
    const [, list, hashcode] = match
    if (!/^[A-Za-z0-9_-]{27}$/.test(hashcode)) return null
    return { list, hashcode, type: 'download' }
  }

  // Full page: /arch/msg/{list}/{hash}/
  match = pathname.match(/^\/arch\/msg\/([^/]+)\/([^/]+)\/?$/)
  if (match) {
    const [, list, hashcode] = match
    if (!/^[A-Za-z0-9_-]{27}$/.test(hashcode)) return null
    return { list, hashcode, type: 'full' }
  }

  return null
}

/**
 * Render template with message data
 */
function renderTemplate (template, data, listName) {
  // Prepare context for template
  const context = {
    ...data,
    // Add computed fields
    list_name: listName,
    formatted_date: formatDate(data.date),
    formatted_updated: formatDate(data.updated),
    detail_url: `/arch/msg/${listName}/${data.hashcode.replace(/=+$/, '')}`,
    download_url: `/arch/msg/${listName}/${data.hashcode.replace(/=+$/, '')}/download`,
    // Parse from email
    from_name: parseEmailName(data.frm),
    from_email: parseEmailAddress(data.frm),
    // Threading helpers
    has_thread: data.thread_depth > 0,
    is_reply: data.in_reply_to !== null,
  }

  return Mustache.render(template, context)
}

/**
 * Render minimal HTML fragment for the search view pane ajax request.
 * Mirrors Django's message_ajax.html: body HTML + thread snippet.
 */
function renderAjaxFragment (data) {
  return `${data.body || ''}\n\n<div id="message-thread">\n    ${data.thread_snippet || ''}\n</div>`
}

/**
 * Format ISO date string to human-readable format
 */
function formatDate (isoString) {
  if (!isoString) return ''

  try {
    const date = new Date(isoString)
    return date.toLocaleString('en-US', {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZoneName: 'short',
    })
  } catch (error) {
    return isoString
  }
}

/**
 * Parse email name from "Name <email>" format
 */
function parseEmailName (fromField) {
  if (!fromField) return ''

  const match = fromField.match(/^(.+?)\s*<.+>$/)
  if (match) {
    return match[1].replace(/^["']|["']$/g, '').trim()
  }

  // If no name, return local part of email
  const emailMatch = fromField.match(/([^@]+)@/)
  return emailMatch ? emailMatch[1] : fromField
}

/**
 * Parse email address from "Name <email>" or plain email format
 */
function parseEmailAddress (fromField) {
  if (!fromField) return ''

  const match = fromField.match(/<(.+?)>/)
  if (match) {
    return match[1]
  }

  return fromField
}

/**
 * Proxy request to origin server
 */
async function proxyToOrigin (request, env, reason = 'default') {
  const originUrl = env.ORIGIN_URL || 'https://mailarchive.ietf.org'
  const url = new URL(request.url)

  // Build origin URL
  const targetUrl = new URL(url.pathname + url.search, originUrl)

  // Create new request with preserved headers
  const newRequest = new Request(targetUrl, {
    method: request.method,
    headers: request.headers,
  })

  // A zone Cache Rule caches anonymous origin message pages and nothing purges them,
  // so their TTL is the worker's to set. cf.cacheTtl takes precedence over Cache Rules
  // (compatibility flag request_cf_overrides_cache_rules).
  const init = isMessagePath(url.pathname) && !isAuthenticated(request)
    ? { cf: { cacheTtl: CACHE_TTL } }
    : {}

  try {
    const response = await fetch(newRequest, init)

    // Clone response and add custom header
    const newResponse = new Response(response.body, response)
    newResponse.headers.set('X-Worker-Action', `proxy-to-origin:${reason}`)

    return newResponse
  } catch (error) {
    console.error('Error proxying to origin:', error.message)

    // Return error response
    return new Response('Service Unavailable', {
      status: 503,
      headers: {
        'Content-Type': 'text/plain',
        'X-Worker-Action': `proxy-error:${reason}`,
      },
    })
  }
}
