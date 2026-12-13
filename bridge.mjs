// OpenCode owns provider authentication. Only the request and its result cross this pipe.
import { readFile, writeFile } from 'node:fs/promises'
import { setTimeout as delay } from 'node:timers/promises'
import { OpenCode } from '@opencode/client'
import { Service } from '@opencode/client/service'

function parseModel(value) {
  const [name, variant] = value.split('#')
  const split = name.indexOf('/')
  if (split < 1 || split === name.length - 1) throw new Error('Invalid model name')
  return { providerID: name.slice(0, split), id: name.slice(split + 1), variant }
}

async function modelFor(client) {
  try {
    const config = JSON.parse(await readFile('opencode.json', 'utf8'))
    if (config.model) return parseModel(config.model)
  } catch (err) {
    if (err.code !== 'ENOENT') throw err
  }
  const { data } = await client.model.default({ location: { directory: process.cwd() } })
  if (!data) throw new Error('No default model')
  return { id: data.id, providerID: data.providerID }
}

try {
  let input = ''
  process.stdin.setEncoding('utf8')
  for await (const chunk of process.stdin) input += chunk
  const request = JSON.parse(input)
  const endpoint = await Service.ensure()
  const client = OpenCode.make({ baseUrl: endpoint.url, headers: Service.headers(endpoint) })
  if (request.catalog) {
    const catalog = {}
    for (const type of ['chat', 'image', 'video']) {
      const options = { location: { directory: process.cwd() } }
      if (type !== 'chat') options.types = [type]
      let { data } = await client.model.list(options)
      if (type === 'chat' && !data.length) ({ data } = await client.model.list())
      catalog[type] = data.map(m => `${m.providerID}/${m.id}`).sort()
    }
    console.log(JSON.stringify(catalog))
  } else if (request.media) {
    const model = parseModel(request.model)
    const generate = client.experimental.generate
    let content, mime
    if (request.media === 'image') {
      const { images } = await generate.image({ model, prompt: request.prompt, n: 1 })
      content = Buffer.from(images[0].data, 'base64')
      mime = images[0].mime
    } else {
      let job = await generate.video.create({ model, prompt: request.prompt })
      while (job.status === 'running') {
        await delay(3500)
        job = await generate.video.get({ id: job.id })
      }
      if (job.status !== 'completed') throw new Error('Video failed')
      const video = job.blobs.find(b => b.type === 'video')
      content = await client.experimental.blob.content({ blobID: video.id })
      mime = video.mime
    }
    const ext = {'image/png':'png','image/jpeg':'jpg','image/webp':'webp','video/mp4':'mp4','video/webm':'webm'}[mime]
    if (!ext || !content.length) throw new Error('Unsupported output format')
    const file = request.destination + '.' + ext
    await writeFile(file, content, { flag: 'wx', mode: 0o600 })
    console.log(JSON.stringify({ file }))
  } else if (request.query) {
    const { data } = await client.websearch.query({ query: request.query })
    console.log(JSON.stringify({ results: data.results }))
  } else {
    const model = request.model ? parseModel(request.model) : await modelFor(client)
    const { text } = await client.experimental.generate.text({ model, prompt: request.prompt })
    console.log(JSON.stringify({ text }))
  }
} catch (err) {
  // Provider errors can include private headers, settings or original requests.
  console.error(err.name)
  process.exitCode = 1
}
