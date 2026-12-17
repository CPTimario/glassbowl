// Pings the API's /health on the cron in wrangler.toml. The Worker's logs show one line per ping:
// "ping 200 in 120 ms". A ping that catches the API asleep waits for it to wake (about a
// minute) and may outlast the Worker's time limit; Render wakes either way. HEAD, so there's
// no body to read.
export default {
  async scheduled(controller, env) {
    const started = Date.now()
    try {
      const response = await fetch(env.HEALTH_URL, {
        method: 'HEAD',
        headers: { 'User-Agent': 'glassbowl-keepalive' },
      })
      console.log(`ping ${response.status} in ${Date.now() - started} ms`)
    } catch (error) {
      console.error(`ping failed after ${Date.now() - started} ms`, error)
    }
  },
}
