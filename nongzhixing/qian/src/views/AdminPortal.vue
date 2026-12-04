<script setup lang="ts">
import {ref,reactive,computed,onMounted,onBeforeUnmount,watch} from 'vue'
import {useRouter,useRoute} from 'vue-router'
import {ElMessage,type FormInstance} from 'element-plus'
import {Crop,DataAnalysis,UserFilled,Document,Collection,Setting,SwitchButton,Menu,Close,FolderOpened,Connection} from '@element-plus/icons-vue'
import {api,post,ADMIN_TOKEN_KEY,type User,type ModuleSpec} from '../api'
import Dashboard from './Dashboard.vue'
import Admin from './Admin.vue'
import Knowledge from './Knowledge.vue'
import Records from './Records.vue'
import Weather from './Weather.vue'
import FilesPage from './Files.vue'
import Devices from './Devices.vue'
const router=useRouter(),route=useRoute()
const user=ref<User>(),modules=ref<ModuleSpec[]>([]),initializing=ref(true),loginBusy=ref(false),error=ref(''),loginForm=ref<FormInstance>(),mobileMenu=ref(false)
const login=reactive({account:'',password:''})
const health=ref<{database:string;redis:boolean}>()
const section=computed(()=>{const rest=route.path.replace(/^\/admin\/?/,'');return rest.split('/')[0]||'dashboard'})
const spec=computed(()=>modules.value.find(m=>m.id===section.value))
const grouped=computed(()=>{const map=new Map<string,ModuleSpec[]>();for(const m of modules.value){if(m.id==='knowledge')continue;if(!map.has(m.group))map.set(m.group,[]);map.get(m.group)!.push(m)}return [...map.entries()]})
watch(()=>route.fullPath,()=>{mobileMenu.value=false})
watch(mobileMenu,open=>{document.body.style.overflow=open?'hidden':''})
function closeMenu(event:KeyboardEvent){if(event.key==='Escape')mobileMenu.value=false}
function resizeMenu(){if(window.innerWidth>760)mobileMenu.value=false}
function unauthorized(event:Event){const detail=(event as CustomEvent<{scope?:string}>).detail;if(detail?.scope==='admin')logout()}
async function bootstrap(){modules.value=await api<ModuleSpec[]>('/modules');try{health.value=await api('/health')}catch{health.value=undefined}}
function logout(){sessionStorage.removeItem(ADMIN_TOKEN_KEY);user.value=undefined;modules.value=[];router.push('/admin')}
async function submitLogin(){
  if(!await loginForm.value?.validate().catch(()=>false))return
  loginBusy.value=true;error.value=''
  try{
    const r=await post<{token:string;user:User}>('/admin/auth/login',{username:login.account.trim(),password:login.password})
    if(r.user.role!=='admin')throw new Error('该账号没有管理后台权限')
    sessionStorage.setItem(ADMIN_TOKEN_KEY,r.token)
    user.value=r.user;login.password='';await bootstrap();ElMessage.success('管理后台登录成功')
  }catch(e){error.value=(e as Error).message;sessionStorage.removeItem(ADMIN_TOKEN_KEY);user.value=undefined}finally{loginBusy.value=false}
}
function navigate(id:string){mobileMenu.value=false;router.push(id==='dashboard'?'/admin':`/admin/${id}`)}
function openUserPortal(){window.location.href='/login'}
onMounted(async()=>{
  window.addEventListener('keydown',closeMenu);window.addEventListener('resize',resizeMenu);window.addEventListener('nx-unauthorized',unauthorized)
  try{
    if(sessionStorage.getItem(ADMIN_TOKEN_KEY)){
      const admin=await api<User>('/admin/auth/me')
      if(admin.role!=='admin')throw new Error('仅管理员可进入后台')
      user.value=admin;await bootstrap()
    }
  }catch{sessionStorage.removeItem(ADMIN_TOKEN_KEY);user.value=undefined}finally{initializing.value=false}
})
onBeforeUnmount(()=>{window.removeEventListener('keydown',closeMenu);window.removeEventListener('resize',resizeMenu);window.removeEventListener('nx-unauthorized',unauthorized);document.body.style.overflow=''})
</script>
<template>
<div v-if="initializing" class="admin-boot"><span class="brand-mark"><el-icon size="28"><Crop/></el-icon></span><p>正在连接系统管理后台…</p></div>
<div v-else-if="!user" class="admin-login-page">
  <section class="login-card admin-login-card">
    <div class="brand"><span class="brand-mark"><el-icon size="25"><Crop/></el-icon></span><div>农知行<small>ADMIN CONSOLE</small></div></div>
    <div class="admin-entry-tag"><el-tag type="success" effect="dark">管理员独立入口</el-tag></div>
    <h2>系统管理后台</h2>
    <p class="auth-subtitle">仅限管理员账号登录，与用户端会话和页面互不影响。</p>
    <el-form ref="loginForm" :model="login" label-position="top" @submit.prevent="submitLogin">
      <el-form-item label="管理员账号 / 手机号" prop="account" :rules="[{required:true,message:'请填写管理员账号',trigger:'blur'}]">
        <el-input v-model="login.account" placeholder="请输入管理员账号" autocomplete="username" @keyup.enter="submitLogin"/>
      </el-form-item>
      <el-form-item label="密码" prop="password" :rules="[{required:true,message:'请填写密码',trigger:'blur'}]">
        <el-input v-model="login.password" placeholder="请输入管理员密码" type="password" show-password autocomplete="current-password" @keyup.enter="submitLogin"/>
      </el-form-item>
      <el-alert v-if="error" :title="error" type="error" :closable="false" style="margin-bottom:18px"/>
      <el-button type="primary" :loading="loginBusy" style="width:100%;height:44px" @click="submitLogin">登录管理后台</el-button>
    </el-form>
    <div class="demo-box">演示管理员：<strong>admin</strong> / <strong>demo123</strong><br/>后台地址固定为 <strong>/admin</strong>，与用户端登录互不干扰。</div>
    <button type="button" class="auth-link" @click="openUserPortal">返回用户端登录</button>
  </section>
</div>
<div v-else class="app-shell admin-shell">
  <button v-if="mobileMenu" class="menu-backdrop" aria-label="关闭导航菜单" @click="mobileMenu=false"></button>
  <aside class="sidebar" :class="{'is-open':mobileMenu}">
    <button class="menu-close" aria-label="关闭导航菜单" @click="mobileMenu=false"><el-icon><Close/></el-icon></button>
    <div class="brand"><span class="brand-mark"><el-icon><Crop/></el-icon></span><div>农知行<small>系统管理后台</small></div></div>
    <el-menu :default-active="section" @select="navigate" :default-openeds="['system-admin']">
      <el-menu-item index="dashboard"><el-icon><DataAnalysis/></el-icon><span>数据看板</span></el-menu-item>
      <el-menu-item index="users"><el-icon><UserFilled/></el-icon><span>用户与权限</span></el-menu-item>
      <el-menu-item index="audit"><el-icon><Document/></el-icon><span>操作日志审计</span></el-menu-item>
      <el-menu-item index="knowledge"><el-icon><Collection/></el-icon><span>知识库管理</span></el-menu-item>
      <el-menu-item index="iot-devices"><el-icon><Connection/></el-icon><span>传感器接入</span></el-menu-item>
      <el-sub-menu v-for="[group,items] in grouped" :key="group" :index="group">
        <template #title><el-icon><Setting/></el-icon><span>{{group}}</span></template>
        <el-menu-item v-for="m in items" :key="m.id" :index="m.id">{{m.title}}</el-menu-item>
      </el-sub-menu>
      <el-menu-item index="weather"><el-icon><DataAnalysis/></el-icon><span>天气中心</span></el-menu-item>
      <el-menu-item index="files"><el-icon><FolderOpened/></el-icon><span>附件管理</span></el-menu-item>
    </el-menu>
    <div class="sidebar-note">管理员：{{user.name}}<br/>账号：{{user.username}}</div>
  </aside>
  <div class="workspace-body">
    <header class="topbar">
      <button class="menu-toggle" aria-label="打开导航菜单" :aria-expanded="mobileMenu" @click="mobileMenu=!mobileMenu"><el-icon><Menu/></el-icon></button>
      <div class="topbar-heading"><div class="topbar-title">系统管理后台</div><div class="muted">用户权限 · 操作审计 · 基础资料 · 系统配置</div></div>
      <div class="flex topbar-status"><el-tag :type="health?.redis?'success':'warning'">Redis {{health?.redis?'在线':'不可用'}}</el-tag><el-tag type="info">{{health?.database}}</el-tag><span class="muted">{{user.name}}</span><el-button text @click="logout"><el-icon><SwitchButton/></el-icon>退出后台</el-button></div>
    </header>
    <main class="main">
      <Dashboard v-if="section==='dashboard'" :user="user" :modules="modules" @navigate="navigate"/>
      <Admin v-else-if="['users','audit'].includes(section)" :section="section"/>
      <Knowledge v-else-if="section==='knowledge'" :user="user"/>
      <Devices v-else-if="section==='iot-devices'"/>
      <Records v-else-if="spec" :key="spec.id" :spec="spec"/>
      <Weather v-else-if="section==='weather'"/>
      <FilesPage v-else-if="section==='files'"/>
      <el-empty v-else description="页面不存在或没有权限"/>
      <div class="footer-note">农知行管理后台 · 管理员与用户端独立登录 · 关键操作均写入审计日志</div>
    </main>
  </div>
</div>
</template>
