<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { EChartsOption } from 'echarts'
import Chart from './Chart.vue'

const SAMPLE_MS = 200
const HISTORY_MS = 30_000
const startedAt = Date.now()
const formatTime = new Intl.DateTimeFormat('zh-CN', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  fractionalSecondDigits: 3,
  hour12: false,
})

function simulate(timestamp: number) {
  const elapsed = (timestamp - startedAt) / 1000
  const airCycle = Math.sin(elapsed / 12)
  return {
    timestamp,
    temperature: 25.2 + 1.5 * airCycle + 0.12 * Math.sin(elapsed * 2.0),
    humidity: 66.0 - 4.5 * airCycle + 0.45 * Math.cos(elapsed * 1.3),
    soil: 42.5 + 4.2 * Math.sin(elapsed / 15 + 0.7) + 0.24 * Math.sin(elapsed * 1.1),
  }
}

const current = ref(simulate(startedAt))
const trend = ref([current.value])
const running = ref(false)
let timer: number | undefined

function update() {
  current.value = simulate(Date.now())
  const last = trend.value.at(-1)
  if (!last || current.value.timestamp - last.timestamp >= 1000) {
    const cutoff = current.value.timestamp - HISTORY_MS
    trend.value = [...trend.value.filter(point => point.timestamp >= cutoff), current.value]
  }
}

function stop() {
  if (timer !== undefined) {
    window.clearInterval(timer)
    timer = undefined
  }
  running.value = false
}

function start() {
  update()
  timer = window.setInterval(update, SAMPLE_MS)
  running.value = true
}

function toggle() {
  if (running.value) stop()
  else start()
}

onMounted(start)
onBeforeUnmount(stop)

const option = computed<EChartsOption>(() => ({
  animation: false,
  color: ['#b26b3f', '#347b76', '#537c40'],
  tooltip: { trigger: 'axis' },
  legend: { bottom: 0 },
  grid: { left: 50, right: 50, top: 24, bottom: 58 },
  xAxis: { type: 'time', minInterval: 1000 },
  yAxis: [
    { type: 'value', name: '°C', min: 20, max: 30 },
    { type: 'value', name: '%', min: 25, max: 85, splitLine: { show: false } },
  ],
  series: [
    { name: '空气温度', type: 'line', showSymbol: false, data: trend.value.map(p => [p.timestamp, Number(p.temperature.toFixed(1))]) },
    { name: '空气湿度', type: 'line', showSymbol: false, yAxisIndex: 1, data: trend.value.map(p => [p.timestamp, Number(p.humidity.toFixed(1))]) },
    { name: '土壤湿度', type: 'line', showSymbol: false, yAxisIndex: 1, data: trend.value.map(p => [p.timestamp, Number(p.soil.toFixed(1))]) },
  ],
}))
</script>

<template>
  <section id="sensor-demo" class="panel sensor-demo" aria-labelledby="sensor-demo-title">
    <div class="demo-header">
      <div>
        <div class="flex">
          <h2 id="sensor-demo-title">传感器实时演示</h2>
          <el-tag type="warning" effect="light">模拟数据</el-tag>
        </div>
        <p class="muted">每秒 5 次更新 · 最近采样 <time :datetime="new Date(current.timestamp).toISOString()">{{ formatTime.format(current.timestamp) }}</time></p>
      </div>
      <el-button size="small" @click="toggle">{{ running ? '暂停演示' : '继续演示' }}</el-button>
    </div>

    <div class="sensor-grid">
      <section class="sensor-card" aria-labelledby="demo-air-title">
        <h3 id="demo-air-title">空气温湿度传感器</h3>
        <dl class="sensor-readings">
          <div>
            <dt>空气温度</dt>
            <dd><output>{{ current.temperature.toFixed(1) }}</output><span>°C</span></dd>
          </div>
          <div>
            <dt>空气湿度</dt>
            <dd><output>{{ current.humidity.toFixed(1) }}</output><span>% RH</span></dd>
          </div>
        </dl>
      </section>
      <section class="sensor-card soil-card" aria-labelledby="demo-soil-title">
        <h3 id="demo-soil-title">土壤湿度传感器</h3>
        <dl class="sensor-readings">
          <div>
            <dt>相对湿度</dt>
            <dd><output>{{ current.soil.toFixed(1) }}</output><span>%</span></dd>
          </div>
        </dl>
      </section>
    </div>

    <h3 class="trend-title">最近 30 秒趋势</h3>
    <Chart :option="option" />
  </section>
</template>

<style scoped>
.sensor-demo {
  scroll-margin-top: 16px;
  border-color: #dce7d6;
}

.demo-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 16px;
}

.demo-header h2 { margin: 0; }
.demo-header p { margin: 6px 0 0; font-variant-numeric: tabular-nums; }

.sensor-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr);
  gap: 12px;
}

.sensor-card {
  border: 1px solid #e0e9dd;
  border-radius: 12px;
  padding: 16px;
  background: #f5f8f2;
}

.soil-card { background: #f6f7ed; }
.sensor-card h3 { color: #35543d; }

.sensor-readings {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin: 0;
}

.soil-card .sensor-readings { grid-template-columns: 1fr; }
.sensor-readings dt { font-size: 13px; color: #52664f; }

.sensor-readings dd {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 5px;
  margin: 2px 0 0;
  color: #31573d;
}

.sensor-readings output {
  font-size: clamp(22px, 3.5vw, 36px);
  font-weight: 650;
  letter-spacing: -.04em;
  font-variant-numeric: tabular-nums;
}

.sensor-readings span { font-size: 13px; color: #52664f; }
.trend-title { margin-top: 19px; }

@media (max-width: 640px) {
  .sensor-grid { grid-template-columns: minmax(0, 1fr); }
}
</style>
