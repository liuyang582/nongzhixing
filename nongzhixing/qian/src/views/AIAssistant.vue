<script setup lang="ts">
import {ref,computed,onMounted,onBeforeUnmount,watch} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import AIReviewStatus from '../components/AIReviewStatus.vue'
const router=useRouter(),route=useRoute()
import {ElMessage} from 'element-plus'
import {api,post,type AIJob,type RecordRow,type User} from '../api'
const props=defineProps<{user:User;initialCrop?:string}>()
const question=ref(''),kind=ref('chat'),crop=ref('番茄'),image=ref(''),imageName=ref(''),loading=ref(false),jobs=ref<AIJob[]>([]),selected=ref<AIJob>(),error=ref(''),confirming=ref(false)
const lands=ref<RecordRow[]>([]),plotId=ref<number>(),growthId=ref<number>(),flow=ref<{land:RecordRow;growth:RecordRow[]}>()
const growths=computed(()=>flow.value?.growth||[])
const kinds=[['chat','农业问答'],['farm','农事建议'],['planting','种植方案辅助'],['market','产销分析'],['diagnosis','作物照片诊断']]
watch(()=>props.initialCrop,name=>{if(name){crop.value=name;kind.value='planting';question.value=`请为${name}整理种植方案所需条件、阶段管理重点和病虫害预防检查。资料不足时明确列出需要补充的地区、品种和土壤信息，不编造参数。`}},{immediate:true})
watch(kind,k=>{if(k!=='diagnosis')clearImage()})
watch(plotId,id=>{growthId.value=undefined;flow.value=undefined;if(id)loadFlow(id)})
watch(growthId,id=>{const g=growths.value.find(r=>r.id===id);const name=String(g?.data?.crop||'');if(name)crop.value=name})
let refreshing=false
async function load(background=false){
  if(refreshing)return
  refreshing=true
  try{
    jobs.value=await api<AIJob[]>('/ai/jobs')
    const current=jobs.value.find(job=>job.id===selected.value?.id)
    if(current)selected.value=current
    else if(selected.value?.status==='待专家确认'){
      const id=selected.value.id
      const reviewed=await api<AIJob>(`/ai/jobs/${id}`)
      if(selected.value?.id===id)selected.value=reviewed
    }
  }catch(e){if(!background)ElMessage.error((e as Error).message)}
  finally{refreshing=false}
}
async function loadLands(){if(props.user.role!=='farmer')return;try{lands.value=(await api<{items:RecordRow[]}>('/records/lands?size=200')).items}catch{lands.value=[]}}
async function loadFlow(id:number){try{const r=await api<{land:RecordRow;growth:RecordRow[]}>(`/plots/${id}/flow`);if(plotId.value!==id)return;flow.value=r;const last=r.growth.at(-1);growthId.value=last?.id;const name=String(last?.data?.crop||r.land.data.crop||'');if(name)crop.value=name}catch(e){flow.value=undefined;ElMessage.error((e as Error).message)}}
watch(()=>route.query.job,async value=>{
  const id=Number(value)
  if(!Number.isSafeInteger(id)||id<=0)return
  try{
    const job=await api<AIJob>(`/ai/jobs/${id}`)
    if(route.query.job===value)selected.value=job
  }catch(e){ElMessage.error((e as Error).message)}
},{immediate:true})
let refreshTimer:number|undefined
onMounted(()=>{
  load();loadLands()
  refreshTimer=window.setInterval(()=>{
    if(!loading.value && (selected.value?.status==='待专家确认'||jobs.value.some(job=>job.status==='待专家确认')))load(true)
  },15000)
})
onBeforeUnmount(()=>window.clearInterval(refreshTimer))
function chooseFile(event:Event){const file=(event.target as HTMLInputElement).files?.[0];if(!file)return;if(!['image/jpeg','image/png','image/webp'].includes(file.type)){ElMessage.error('请选择 JPG、PNG 或 WebP 图片');(event.target as HTMLInputElement).value='';return}if(file.size>10*1024*1024){ElMessage.error('图片不能超过 10 MB');(event.target as HTMLInputElement).value='';return}const reader=new FileReader();reader.onload=()=>{image.value=String(reader.result);imageName.value=file.name;kind.value='diagnosis'};reader.onerror=()=>ElMessage.error('照片读取失败');reader.readAsDataURL(file)}
function clearImage(){image.value='';imageName.value=''}
async function analyze(){if(question.value.trim().length<2){ElMessage.warning('请描述至少两个字的问题');return}if(kind.value==='diagnosis'&&!image.value){ElMessage.warning('请先上传作物照片');return}loading.value=true;error.value='';selected.value=undefined;try{const payload:Record<string,unknown>={question:question.value,kind:kind.value,crop:crop.value,image:image.value};if(kind.value==='diagnosis'&&props.user.role==='farmer'){if(plotId.value)payload.plot_id=plotId.value;if(growthId.value)payload.growth_id=growthId.value}selected.value=await post<AIJob>('/ai/analyze',payload);await load()}catch(e){error.value=(e as Error).message}finally{loading.value=false}}
async function confirm(){
  if(!selected.value||confirming.value)return
  confirming.value=true
  try{
    const result=await post<{task_id:number}>(`/ai/jobs/${selected.value.id}/confirm`,{})
    await load()
    ElMessage.success(`已创建现场巡检任务 #${result.task_id}`)
  }catch(e){ElMessage.error((e as Error).message)}
  finally{confirming.value=false}
}
</script>
<template><div class="page-title"><div><h1>农业智能助手</h1><p>千问多模态＋LangChain＋LangGraph · 内部知识库检索增强 · 分析记录保存至数据库</p></div><div class="flex"><el-button @click="router.push('/workspace/knowledge')">浏览知识库</el-button><el-tag type="success">千问视觉 · RAG 增强</el-tag></div></div>
<div class="columns ai-columns"><section class="panel"><h2>提交问题与资料</h2><el-form label-position="top"><el-form-item label="分析类型"><el-select v-model="kind"><el-option v-for="k in kinds" :key="k[0]" :label="k[1]" :value="k[0]"/></el-select></el-form-item><el-form-item label="作物"><el-input v-model="crop" maxlength="64" placeholder="例如 番茄 / 水稻"/></el-form-item><template v-if="kind==='diagnosis'&&user.role==='farmer'"><el-form-item label="关联地块（可选）"><el-select v-model="plotId" clearable placeholder="不关联也可诊断；关联后可生成地块巡检任务" style="width:100%"><el-option v-for="l in lands" :key="l.id" :label="l.title" :value="l.id"/></el-select></el-form-item><el-form-item v-if="plotId" label="关联生长记录（可选）"><el-select v-model="growthId" clearable placeholder="选择本次照片所属批次" style="width:100%"><el-option v-for="g in growths" :key="g.id" :value="g.id" :label="g.title+' · '+String(g.data.stage||'')"/></el-select></el-form-item><el-alert v-if="!plotId" title="未关联地块的照片也会送审。需要创建巡检任务时，请先关联地块。" type="info" :closable="false" style="margin-bottom:16px"/></template><el-form-item label="作物照片（照片诊断必填）"><div class="flex" style="width:100%"><label class="el-button el-button--primary is-plain" style="cursor:pointer">选择照片<input type="file" accept="image/jpeg,image/png,image/webp" style="display:none" @change="chooseFile"/></label><el-button v-if="image" @click="clearImage">移除照片</el-button></div><div v-if="imageName" class="muted" style="margin-top:6px">已选择：{{imageName}}（提交后发送给视觉模型）</div><img v-if="image" :src="image" class="diag-preview" alt="作物照片预览"/></el-form-item><el-form-item label="问题描述（必填）"><el-input v-model="question" type="textarea" :rows="5" maxlength="4000" show-word-limit placeholder="说明品种、地区、生长阶段、发生时间、近期农事和异常现象"/></el-form-item><el-button v-if="user.role==='farmer'" @click="router.push('/workspace/planting-flow')">进入地块照片分析与任务流程</el-button><el-alert v-if="error" :title="error" type="error" :closable="false" style="margin:16px 0"/><el-button type="primary" :loading="loading" @click="analyze" style="margin-top:20px">{{loading?(kind==='diagnosis'?'正在观察照片并检索知识库…':'正在分析，请稍候'):'开始 AI 分析'}}</el-button></el-form><p class="muted">上传照片将发送给你配置的模型服务。结果为初筛，不自动施药，不保证增产或价格。</p></section>
<section class="panel"><h2>分析结果与流程</h2><template v-if="selected"><el-tag :type="selected.status==='待专家确认'?'warning':selected.status==='专家已驳回'?'danger':undefined">{{selected.status}}</el-tag><el-steps :active="selected.steps.length" finish-status="success" direction="vertical" style="margin:20px 0"><el-step v-for="s in selected.steps" :key="s" :title="s"/></el-steps><AIReviewStatus :job="selected"/><template v-if="selected.result.answer"><el-alert v-if="selected.kind==='diagnosis'&&!selected.result.plot_id" title="本次照片诊断未关联地块，结果仅供参考；如需生成巡检任务，请重新分析并关联地块和生长记录。" type="info" :closable="false" style="margin-bottom:16px"/><el-collapse v-if="selected.result.observation" class="observation-box"><el-collapse-item title="模型视觉观察（用于 RAG 检索的图片线索）"><div class="prewrap">{{selected.result.observation}}</div></el-collapse-item></el-collapse><div class="prewrap ai-answer" role="region" aria-label="AI 分析回答" tabindex="0">{{selected.result.answer}}</div><div v-if="selected.result.citations?.length" class="knowledge-refs"><h3>参考知识（RAG 检索）</h3><article v-for="(hit,index) in selected.result.citations" :key="hit.id" class="knowledge-ref"><strong>[{{index+1}}] {{hit.title}}</strong><div class="tags"><el-tag size="small">{{hit.doc_id}}</el-tag><el-tag size="small" type="info">{{hit.domain_l2}}</el-tag><el-tag size="small" type="warning">{{hit.stability}}</el-tag><el-tag size="small" :type="hit.risk_level==='高'?'danger':hit.risk_level==='中'?'warning':'success'">风险 {{hit.risk_level}}</el-tag></div><p>{{hit.snippet}}</p><p class="muted">来源：{{hit.source||'未标注'}}</p></article></div><el-alert v-else title="知识库未检索到直接依据，回答中的结论需补充资料或农技复核。" type="warning" :closable="false" style="margin-top:16px"/><div class="danger-note" style="margin-top:20px">用药必须核验具体产品登记与标签；建议不会直接控制设备或扣减库存。</div></template><el-button v-if="selected.status==='专家已确认'&&user.role==='farmer'&&(selected.kind!=='diagnosis'||selected.result.plot_id)" type="primary" :loading="confirming" @click="confirm" style="margin-top:16px">创建现场巡检任务</el-button></template><el-empty v-else :description="loading?'正在读取授权数据并调用千问…':'提交问题后可在此查看进度和结果'"/></section></div>
<section class="panel"><div class="flex between"><h2>历史分析记录</h2><el-button @click="load()">刷新审核状态</el-button></div><el-table :data="jobs" @row-click="selected=$event" style="cursor:pointer"><el-table-column prop="question" label="问题" min-width="260" show-overflow-tooltip/><el-table-column prop="kind" label="类型"/><el-table-column prop="status" label="状态"/><el-table-column label="时间"><template #default="{row}">{{row.created_at.slice(0,19).replace('T',' ')}}</template></el-table-column></el-table></section>
</template>

<style scoped>
.ai-columns{align-items:start}
.ai-answer{max-height:clamp(280px,55vh,640px);overflow-y:auto;padding-right:8px}
.ai-answer:focus-visible{outline:2px solid var(--el-color-primary);outline-offset:4px}
.knowledge-refs{margin-top:20px;padding-top:16px;border-top:1px solid var(--el-border-color-lighter)}
.knowledge-refs h3{margin:0 0 12px}
.knowledge-ref{padding:12px;margin-bottom:10px;background:#f7faf7;border:1px solid #e2ece2;border-radius:10px}
.knowledge-ref p{margin:8px 0 0;line-height:1.7}
.diag-preview{max-width:100%;max-height:240px;margin-top:10px;border-radius:10px;border:1px solid var(--el-border-color-lighter);object-fit:contain}
.observation-box{margin-bottom:16px}
</style>
