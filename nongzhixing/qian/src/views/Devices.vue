<script setup lang="ts">
import {ref,reactive,onMounted} from 'vue'
import {ElMessage,ElMessageBox,type FormInstance} from 'element-plus'
import {api,post} from '../api'
// 设备档案：令牌哈希只在后端保存，列表接口不会返回任何密钥
type Dev={id:number;device_no:string;kind:string;plot_id:number;plot:string|null;owner:string|null;org:string;frequency:number;enabled:boolean;online:boolean;last_seen:string|null;created_at:string}
type PlotOpt={id:number;title:string;crop:string|null;owner:string|null;org:string}
const devices=ref<Dev[]>([]),plots=ref<PlotOpt[]>([]),loading=ref(false),saving=ref(false)
const dialog=ref(false),formRef=ref<FormInstance>()
const form=reactive({device_no:'',kind:'温湿度传感器',plot_id:undefined as number|undefined,frequency:60})
const tokenInfo=ref<{token:string;note:string;label:string}|null>(null)
const kinds=['温湿度传感器','土壤传感器','虫情灯','摄像头']
async function load(){loading.value=true;try{const [d,p]=await Promise.all([api<Dev[]>('/admin/devices'),api<PlotOpt[]>('/admin/plot-options')]);devices.value=d;plots.value=p}catch(e){ElMessage.error((e as Error).message)}finally{loading.value=false}}
onMounted(load)
function open(){Object.assign(form,{device_no:'',kind:'温湿度传感器',plot_id:plots.value[0]?.id,frequency:60});dialog.value=true}
async function save(){
  if(!await formRef.value?.validate().catch(()=>false))return
  saving.value=true
  try{
    const r=await post<Dev&{token:string;token_note:string}>('/admin/devices',form)
    tokenInfo.value={token:r.token,note:r.token_note,label:`设备 ${r.device_no}`};dialog.value=false;await load()
  }catch(e){ElMessage.error((e as Error).message)}finally{saving.value=false}
}
async function rotate(row:Dev){
  try{await ElMessageBox.confirm(`轮换后设备 ${row.device_no} 的旧令牌立即失效，需要同步更新设备配置。`,'轮换设备令牌',{type:'warning'})}catch{return}
  try{const r=await post<Dev&{token:string;token_note:string}>(`/admin/devices/${row.id}/rotate`,{});tokenInfo.value={token:r.token,note:r.token_note,label:`设备 ${row.device_no}`};await load()}catch(e){ElMessage.error((e as Error).message)}
}
async function toggle(row:Dev){try{await post(`/admin/devices/${row.id}/toggle`,{});await load()}catch(e){ElMessage.error((e as Error).message)}}
async function copy(){if(!tokenInfo.value)return;try{await navigator.clipboard.writeText(tokenInfo.value.token);ElMessage.success('令牌已复制')}catch{ElMessage.warning('浏览器不允许自动复制，请手动选中复制')}}
function fmt(v:string|null){return v?v.replace('T',' ').slice(0,19):'—'}
</script>
<template>
<div class="page-title"><div><h1>传感器接入</h1><p>登记设备并绑定地块；令牌只显示一次，数据会写入对应地块的环境监测台账</p></div><el-button type="primary" @click="open">登记设备</el-button></div>
<el-alert title="设备通过 X-Device-Token 头调用 POST /api/iot/ingest 上报；来源固定为“传感器”，阈值告警与看板沿用现有规则。" type="info" :closable="false" style="margin-bottom:16px"/>
<section class="panel">
  <el-table :data="devices" v-loading="loading" empty-text="尚未登记设备">
    <el-table-column prop="device_no" label="设备编号" min-width="140"/>
    <el-table-column prop="kind" label="类型" width="130"/>
    <el-table-column label="绑定地块" min-width="150"><template #default="{row}">{{row.plot||'—'}}</template></el-table-column>
    <el-table-column label="所属主体" min-width="130"><template #default="{row}">{{row.owner||'—'}}</template></el-table-column>
    <el-table-column label="在线" width="90"><template #default="{row}"><el-tag :type="row.online?'success':'info'">{{row.online?'在线':'离线'}}</el-tag></template></el-table-column>
    <el-table-column label="最近上报" min-width="170"><template #default="{row}">{{fmt(row.last_seen)}}</template></el-table-column>
    <el-table-column label="状态" width="90"><template #default="{row}"><el-tag :type="row.enabled?'success':'danger'">{{row.enabled?'启用':'停用'}}</el-tag></template></el-table-column>
    <el-table-column label="操作" width="170"><template #default="{row}"><el-button link type="primary" @click="rotate(row)">轮换令牌</el-button><el-button link @click="toggle(row)">{{row.enabled?'停用':'启用'}}</el-button></template></el-table-column>
  </el-table>
</section>
<el-dialog v-model="dialog" title="登记接入设备" width="520px" destroy-on-close>
  <el-form ref="formRef" :model="form" label-position="top">
    <el-form-item label="设备编号" prop="device_no" :rules="[{required:true,message:'填写设备编号'},{pattern:/^[A-Za-z0-9_.:-]{1,64}$/,message:'只允许字母、数字、下划线、点、冒号、短横线'}]"><el-input v-model="form.device_no" placeholder="例如 SENSOR-GH01"/></el-form-item>
    <el-form-item label="设备类型"><el-select v-model="form.kind"><el-option v-for="k in kinds" :key="k" :label="k" :value="k"/></el-select></el-form-item>
    <el-form-item label="绑定地块" prop="plot_id" :rules="[{required:true,message:'选择绑定地块'}]"><el-select v-model="form.plot_id" filterable placeholder="选择地块"><el-option v-for="p in plots" :key="p.id" :value="p.id" :label="`${p.title}${p.org?' · '+p.org:''}`"/></el-select></el-form-item>
    <el-form-item label="采集周期（秒）"><el-input-number v-model="form.frequency" :min="1" :max="86400"/></el-form-item>
    <el-alert title="登记成功后会显示一次设备令牌；后端只保存哈希，遗失只能轮换。" type="warning" :closable="false"/>
  </el-form>
  <template #footer><el-button @click="dialog=false">取消</el-button><el-button type="primary" :loading="saving" @click="save">登记并生成令牌</el-button></template>
</el-dialog>
<el-dialog :model-value="!!tokenInfo" title="设备令牌（仅显示一次）" width="560px" @close="tokenInfo=null">
  <template v-if="tokenInfo">
    <p>{{tokenInfo.label}}。请立即写入设备固件或网关配置：</p>
    <el-input :model-value="tokenInfo.token" readonly style="margin-bottom:12px"/>
    <el-alert :title="tokenInfo.note" type="warning" :closable="false"/>
  </template>
  <template #footer><el-button @click="tokenInfo=null">关闭</el-button><el-button type="primary" @click="copy">复制令牌</el-button></template>
</el-dialog>
</template>
