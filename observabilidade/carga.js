import http from 'k6/http'
import encoding from 'k6/encoding'
import {check} from 'k6'

export const options = {
  scenarios: {chat: {executor: 'per-vu-iterations', vus: 3, iterations: 2, maxDuration: '4m'}},
  thresholds: {checks: ['rate==1'], http_req_failed: ['rate==0'], http_req_duration: ['p(95)<85000']}
}

export default function () {
  const inicio = Date.now()
  const auth = 'Basic ' + encoding.b64encode('demo:' + __ENV.SENHA_TESTE)
  const url = 'http://host.docker.internal:17861'
  const params = {headers: {'Content-Type': 'application/json', Authorization: auth}, timeout: '95s', redirects: 0}
  const r = http.post(url + '/agente', JSON.stringify({
    acao: 'perguntar', pergunta: 'Quanto custa a inscrição para graduação?'
  }), params)
  check(r, {
    'valor e fonte': r => r.status === 200 && r.json('resposta').includes('55') && r.json('fontes').length > 0,
    'rastro': r => Boolean(r.headers.Traceparent)
  })
  if (r.status === 200) {
    const medicao = http.post(url + '/telemetria', JSON.stringify({
      segundos: (Date.now()-inicio)/1000, pai: r.headers.Traceparent
    }), params)
    check(medicao, {'tempo aceito': r => r.status === 204})
  }
}
