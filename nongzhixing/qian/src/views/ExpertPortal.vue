<script setup lang="ts">
import {onBeforeUnmount,onMounted,ref} from 'vue'
import {Crop} from '@element-plus/icons-vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {api,post,download,EXPERT_TOKEN_KEY,type AIJob,type User} from '../api'

const user=ref<User>()
const account=ref('')
const password=ref('')
const busy=ref(false)
const loading=ref(false)
const booting=ref(true)
const jobs=ref<AIJob[]>([])
const comments=ref<Record<number,string>>({})
const submitting=ref<number>()

function logout(){
  sessionStorage.removeItem(EXPERT_TOKEN_KEY)
  user.value=undefined
  jobs.value=[]
  comments.value={}
  password.value=''
}

function onUnauthorized(event:Event){
  if((event as CustomEvent<{scope:string}>).detail?.scope==='expert')logout()
}

async function load(){
  if(!user.value||loading.value)return
  loading.value=true
  try{
    const rows=await api<AIJob[]>('/expert/reviews')
    if(user.value)jobs.value=rows
  }catch(e){ElMessage.error((e as Error).message)}
  finally{loading.value=false}
}

async function login(){
  if(busy.value||!account.value.trim()||!password.value)return
  busy.value=true
  try{
    const session=await post<{token:string;user:User}>('/expert/auth/login',{
      username:account.value.trim(),password:password.value
    })
    sessionStorage.setItem(EXPERT_TOKEN_KEY,session.token)
    user.value=session.user
    password.value=''
    await load()
  }catch(e){ElMessage.error((e as Error).message)}
  finally{busy.value=false}
}

async function photo(job:AIJob){
  try{await download(`/expert/reviews/${job.id}/photo`,'田间分析照片')}
  catch(e){ElMessage.error((e as Error).message)}
}

async function review(job:AIJob,decision:'approve'|'reject'){
  if(submitting.value!==undefined)return
  const comment=comments.value[job.id]?.trim()
  if(!comment||comment.length<2){
    ElMessage.warning('请填写至少两个字符的审核意见')
    return
  }
  submitting.value=job.id
  try{
    try{
      await ElMessageBox.confirm('审核意见将回传给提交分析的用户。',decision==='approve'?'确认通过':'确认驳回')
    }catch{return}
    await post(`/expert/reviews/${job.id}`,{decision,comment})
    jobs.value=jobs.value.filter(item=>item.id!==job.id)
    delete comments.value[job.id]
    ElMessage.success('审核意见已回传用户')
    await load()
  }catch(e){
    ElMessage.error((e as Error).message)
    await load()
  }finally{submitting.value=undefined}
}

onMounted(async()=>{
  window.addEventListener('nx-unauthorized',onUnauthorized)
  try{
    if(sessionStorage.getItem(EXPERT_TOKEN_KEY)){
      user.value=await api<User>('/expert/auth/me')
      await load()
    }
  }catch(e){
    logout()
    ElMessage.error((e as Error).message)
  }finally{booting.value=false}
})
onBeforeUnmount(()=>window.removeEventListener('nx-unauthorized',onUnauthorized))
</script>

<template>
  <main class="expert-page">
    <header class="expert-head">
      <div class="brand">
        <span class="brand-mark"><el-icon><Crop/></el-icon></span>
        <div>农知行<small>农业专家审核工作台</small></div>
      </div>
      <el-button v-if="user" @click="logout">退出登录</el-button>
      <a v-else href="/login">返回用户登录</a>
    </header>
    <div v-if="booting" class="empty">正在连接审核工作台…</div>
    <section v-else-if="!user" class="panel expert-login">
      <h1>农业专家登录</h1>
      <el-form label-position="top" @submit.prevent="login">
        <el-form-item label="专家账号">
          <el-input v-model="account" autocomplete="username"/>
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="password" type="password" show-password autocomplete="current-password"/>
        </el-form-item>
        <el-button native-type="submit" type="primary" :loading="busy" :disabled="!account.trim()||!password">登录审核工作台</el-button>
      </el-form>
    </section>
    <template v-else>
      <div class="page-title">
        <div><h1>待审核分析</h1><p>{{user.name}} · {{user.district}}</p></div>
        <el-button :loading="loading" :disabled="submitting!==undefined" @click="load">刷新队列</el-button>
      </div>
      <el-empty v-if="!jobs.length&&!loading" description="当前没有待审核的分析"/>
      <article v-for="job in jobs" :key="job.id" class="panel expert-job">
        <div class="flex between">
          <strong>{{job.result.crop||'未指定作物'}} · {{job.result.plot||'未关联地块'}}</strong>
          <span class="muted">#{{job.id}} · {{job.org}} · {{job.created_at.slice(0,19).replace('T',' ')}}</span>
        </div>
        <h3>用户问题</h3>
        <p class="prewrap">{{job.question}}</p>
        <el-button v-if="job.result.photo_id" @click="photo(job)">下载田间照片</el-button>
        <el-collapse>
          <el-collapse-item title="AI 分析草稿">
            <div class="prewrap">{{job.result.answer}}</div>
          </el-collapse-item>
          <el-collapse-item v-if="job.result.observation||job.result.land||job.result.records?.length||job.result.citations?.length" title="分析依据">
            <p v-if="job.result.observation" class="prewrap">{{job.result.observation}}</p>
            <ul v-if="job.result.citations?.length">
              <li v-for="hit in job.result.citations" :key="hit.id">{{hit.title}} · {{hit.source}}</li>
            </ul>
            <pre v-if="job.result.land||job.result.records?.length" class="prewrap">{{JSON.stringify({地块:job.result.land,记录:job.result.records,天气:job.result.weather},null,2)}}</pre>
          </el-collapse-item>
        </el-collapse>
        <el-form label-position="top">
          <el-form-item label="专家审核意见">
            <el-input v-model="comments[job.id]" type="textarea" :rows="4" maxlength="6000" placeholder="填写判断依据、建议或需要补充的资料"/>
          </el-form-item>
          <div class="flex">
            <el-button type="primary" :disabled="submitting!==undefined" @click="review(job,'approve')">确认并回传</el-button>
            <el-button type="danger" plain :disabled="submitting!==undefined" @click="review(job,'reject')">驳回并回传</el-button>
          </div>
        </el-form>
      </article>
    </template>
  </main>
</template>

<style scoped>
.expert-page{max-width:1120px;min-height:100vh;margin:auto;padding:28px}
.expert-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:38px}
.expert-login{max-width:480px;margin:8vh auto}
.expert-login h1{margin-top:0}
.expert-job h3{margin:20px 0 8px}
.expert-job .el-form,.expert-job .el-collapse{margin-top:18px}
@media(max-width:760px){
  .expert-page{padding:18px 12px}
  .expert-head{margin-bottom:24px}
  .expert-job .flex.between{align-items:flex-start;flex-direction:column}
}
</style>
