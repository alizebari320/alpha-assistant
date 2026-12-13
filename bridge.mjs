// OpenCode owns provider authentication. Only the request and its result cross this pipe.
import { readFile } from 'node:fs/promises'
import { OpenCode } from '@opencode/client'
import { Service } from '@opencode/client/service'

async function modelFor(client) {
  try {
    const config = JSON.parse(await readFile('opencode.json', 'utf8'))
    if (config.model) {
      const [name, variant] = config.model.split('#')
      const split = name.indexOf('/')
      if (split < 1 || split === name.length - 1) throw new Error('Invalid model name')
      return { providerID: name.slice(0, split), id: name.slice(split + 1), variant }
    }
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
  if (request.query) {
    const { data } = await client.websearch.query({ query: request.query })
    console.log(JSON.stringify({ results: data.results }))
  } else {
    const model = await modelFor(client)
    const { text } = await client.experimental.generate.text({ model, prompt: request.prompt })
    console.log(JSON.stringify({ text }))
  }
} catch (err) {
  // Provider errors can include private headers, settings or original requests.
  console.error(err.name)
  process.exitCode = 1
}
