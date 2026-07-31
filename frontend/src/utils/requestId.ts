const WEB_CRYPTO_ERROR = '当前浏览器不支持安全随机数生成，无法创建 request_id'

export function createRequestId(prefix: string): string {
  const cryptoApi = globalThis.crypto
  if (!cryptoApi) throw new Error(WEB_CRYPTO_ERROR)

  if (typeof cryptoApi.randomUUID === 'function') {
    return `${prefix}${cryptoApi.randomUUID()}`
  }
  if (typeof cryptoApi.getRandomValues !== 'function') {
    throw new Error(WEB_CRYPTO_ERROR)
  }

  const bytes = cryptoApi.getRandomValues(new Uint8Array(16))
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  const uuid = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
  return `${prefix}${uuid}`
}
