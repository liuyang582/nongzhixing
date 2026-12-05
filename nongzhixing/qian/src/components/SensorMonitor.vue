<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import type { EChartsOption } from 'echarts'
import { token, type RecordRow } from '../api'
import Chart from './Chart.vue'

type Reading = {
  time: number
  temperature: number | null
  humidity: number | null
  soil: number | null
  soil_raw: number | null
  soil_voltage: number | null
}
type BridgeState = 'live' | 'waiting' | 'unavailable' | 'stale'
type SensorState = BridgeState | 'connecting' | 'history'
type SensorEvent = { state: BridgeState; port?: string; plot?: string; samples: Reading[] }

const props = defineProps<{ history: RecordRow[] }>()
const HISTORY_MS = 300_000
const clock = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit', minute: '2-digit', second: '2-digit', fractionalSecondDigits: 3, hour12: false,
})
const statuses: Record<SensorState, string> = {
  connecting: '正在连接传感器',
  live: '实时实测',
  waiting: '等待串口读数',
  unavailable: '传感器连接中断',
  stale: '采样暂停',
  history: '平台实测历史',
}
const state = ref<SensorState>('connecting')
const port = ref('')
const plot = ref('')
const series = ref<'air' | 'soil'>('air')
const latestLive = shallowRef<Reading>()
const liveTrend = shallowRef<Reading[]>([])
let buffer: Reading[] = []
let lastPlotAt = 0
let controller: AbortController | undefined
let retry: number | undefined

function numeric(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

const historical = computed<Reading[]>(() => props.history.map(row => ({
  time: Date.parse(row.created_at),
  temperature: numeric(row.data.temperature),
  humidity: numeric(row.data.humidity),
  soil: numeric(row.data.soil),
  soil_raw: null,
  soil_voltage: null,
})).filter(point => Number.isFinite(point.time)))
const latest = computed(() => latestLive.value ?? historical.value.at(-1))
const trend = computed(() => latestLive.value ? liveTrend.value : historical.value)
const calibrated = computed(() => latest.value?.soil != null)
const saturated = computed(() => !calibrated.value && latest.value?.soil_voltage != null &&
  (latest.value.soil_raw === 65535 || latest.value.soil_voltage >= 3.1))
const latestLabel = computed(() => {
  if (!latest.value) return state.value === 'history' ? '暂无实测数据' : '等待首笔实测数据'
  const time = clock.format(latest.value.time)
  if (!latestLive.value) return '最近入库 ' + time
  return (state.value === 'live' ? '最近采样 ' : '最后读数 ') + time
})

function receive(event: SensorEvent, first: boolean) {
  state.value = event.state
  if (event.port) port.value = event.port
  if (event.plot) plot.value = event.plot
  const sample = event.samples.at(-1)
  if (!sample) return

  if (first) buffer = [...event.samples]
  else buffer.push(...event.samples)
  latestLive.value = sample

  if (first || sample.time - lastPlotAt >= 1000) {
    const cutoff = sample.time - HISTORY_MS
    buffer = buffer.filter(reading => reading.time >= cutoff)
    liveTrend.value = [...buffer]
    lastPlotAt = sample.time
  }
}

async function connect() {
  const connection = new AbortController()
  controller = connection
  const signal = connection.signal
  let reconnect = true

  try {
    const response = await fetch('/api/iot/live', {
      signal,
      headers: { Accept: 'text/event-stream', Authorization: 'Bearer ' + token() },
    })
    if (response.status === 404 || response.status === 403) {
      state.value = 'history'
      reconnect = false
      return
    }
    if (response.status === 401) {
      reconnect = false
      window.dispatchEvent(new CustomEvent('nx-unauthorized', { detail: { scope: 'user' } }))
      return
    }
    if (!response.ok || !response.body) throw new Error('Sensor stream unavailable')

    const reader = response.body.getReader()
    try {
      const decoder = new TextDecoder()
      let pending = ''
      let first = true
      while (!signal.aborted) {
        const { done, value } = await reader.read()
        if (done) break
        pending += decoder.decode(value, { stream: true })
        let boundary = pending.indexOf('\n\n')
        while (boundary >= 0) {
          const event = pending.slice(0, boundary)
          pending = pending.slice(boundary + 2)
          if (event.startsWith('data: ')) {
            const message = JSON.parse(event.slice(6)) as SensorEvent
            receive(message, first)
            if (message.samples.length) first = false
          }
          boundary = pending.indexOf('\n\n')
        }
      }
    } finally {
      reader.releaseLock()
    }
    if (!signal.aborted) state.value = 'unavailable'
  } catch {
    if (!signal.aborted) state.value = 'unavailable'
  } finally {
    const shouldRetry = reconnect && !signal.aborted
    connection.abort()
    if (shouldRetry) retry = window.setTimeout(connect, 2000)
  }
}

onMounted(connect)
onBeforeUnmount(() => {
  if (retry !== undefined) window.clearTimeout(retry)
  controller?.abort()
})

const soilField = computed(() => calibrated.value ? 'soil' : 'soil_voltage')
const soilUnit = computed(() => calibrated.value ? '%' : 'V')
const canPlot = computed(() => trend.value.some(point =>
  series.value === 'air'
    ? point.temperature !== null || point.humidity !== null
    : point[soilField.value] !== null,
))

const option = computed<EChartsOption>(() => {
  const points = trend.value
  const air = series.value === 'air'
  return {
    animation: false,
    color: air ? ['#b26b3f', '#347b76'] : ['#537c40'],
    tooltip: { trigger: 'axis' },
    legend: { bottom: 0 },
    grid: { left: 42, right: air ? 42 : 16, top: 30, bottom: 56 },
    xAxis: { type: 'time', minInterval: 1000 },
    yAxis: air
      ? [{ type: 'value', name: '°C', scale: true },
         { type: 'value', name: '% RH', scale: true, splitLine: { show: false } }]
      : [{ type: 'value', name: soilUnit.value, scale: true }],
    series: air
      ? [
          { name: '空气温度', type: 'line', showSymbol: false, data: points.map(p => [p.time, p.temperature]) },
          { name: '空气湿度', type: 'line', showSymbol: false, yAxisIndex: 1, data: points.map(p => [p.time, p.humidity]) },
        ]
      : [
          { name: calibrated.value ? '土壤相对湿度' : '探针电压', type: 'line', showSymbol: false,
            data: points.map(p => [p.time, p[soilField.value]]) },
        ],
  }
})
</script>

<template>
  <section class="panel sensor-monitor" aria-labelledby="sensor-monitor-title">
    <div class="monitor-header">
      <div>
        <h2 id="sensor-monitor-title">环境监测趋势</h2>
        <p class="muted">
          <template v-if="plot">{{ plot }} · </template>
          <template v-if="port">{{ port }} · </template>
          <time v-if="latest" :datetime="new Date(latest.time).toISOString()">{{ latestLabel }}</time>
          <span v-else>{{ latestLabel }}</span>
        </p>
      </div>
      <el-tag :type="state === 'live' ? 'success' : state === 'history' ? 'info' : 'warning'">
        {{ statuses[state] }}
      </el-tag>
    </div>

    <div class="sensor-grid">
      <section class="sensor-card" aria-labelledby="sensor-air-title">
        <h3 id="sensor-air-title">空气温湿度传感器</h3>
        <dl class="sensor-readings">
          <div>
            <dt>空气温度</dt>
            <dd><output>{{ latest?.temperature?.toFixed(2) ?? '—' }}</output><span>°C</span></dd>
          </div>
          <div>
            <dt>空气湿度</dt>
            <dd><output>{{ latest?.humidity?.toFixed(2) ?? '—' }}</output><span>% RH</span></dd>
          </div>
        </dl>
      </section>
      <section class="sensor-card soil-card" aria-labelledby="sensor-soil-title">
        <h3 id="sensor-soil-title">土壤湿度传感器</h3>
        <dl class="sensor-readings">
          <div>
            <dt>{{ calibrated ? '相对湿度' : '探针电压' }}</dt>
            <dd><output>{{ calibrated ? latest?.soil?.toFixed(1) : latest?.soil_voltage?.toFixed(3) ?? '—' }}</output><span>{{ soilUnit }}</span></dd>
          </div>
        </dl>
        <p v-if="saturated || latestLive && !calibrated" class="muted soil-note">
          {{ saturated ? '接近量程上限 · 湿度待标定' : '湿度待标定' }}
        </p>
      </section>
    </div>

    <div class="trend-heading">
      <h3>{{ latestLive ? '最近 5 分钟' : '最近实测记录' }}</h3>
      <el-radio-group v-model="series" size="small" aria-label="趋势指标">
        <el-radio-button value="air">空气温湿度</el-radio-button>
        <el-radio-button value="soil">土壤读数</el-radio-button>
      </el-radio-group>
    </div>
    <Chart v-if="canPlot" :option="option" :aria-label="series === 'air' ? '空气温湿度趋势' : '土壤读数趋势'" />
    <div v-else class="empty">暂无可用的实测记录</div>
  </section>
</template>

<style scoped>
.sensor-monitor { border-color: #dce7d6; }
.monitor-header, .trend-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}

.monitor-header { margin-bottom: 16px; }
.monitor-header h2, .trend-heading h3 { margin: 0; }
.monitor-header p { margin: 6px 0 0; font-variant-numeric: tabular-nums; }

.sensor-grid { display: grid; grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr); gap: 10px; }
.sensor-card {
  min-width: 0;
  border: 1px solid #e0e9dd;
  border-radius: 12px;
  padding: 13px 12px;
  background: #f5f8f2;
}
.soil-card { background: #f6f7ed; }
.sensor-card h3 { color: #35543d; }

.sensor-readings { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 0; }
.soil-card .sensor-readings { grid-template-columns: 1fr; }
.sensor-readings dt { font-size: 12px; color: #52664f; }
.sensor-readings dd {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px;
  margin: 2px 0 0;
  color: #31573d;
}
.sensor-readings output {
  font-size: clamp(22px, 2.4vw, 33px);
  font-weight: 650;
  letter-spacing: -.04em;
  font-variant-numeric: tabular-nums;
}
.sensor-readings span { font-size: 12px; color: #52664f; }
.soil-note { margin: 3px 0 0; }
.trend-heading { margin: 16px 0 6px; }
@media (max-width: 480px) {
  .sensor-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
