<script setup lang="ts">
import {ref,reactive,onBeforeUnmount} from 'vue'
import {ElMessage,type FormInstance,type FormItemRule} from 'element-plus'
import {Crop} from '@element-plus/icons-vue'
import {post,type User} from '../api'
const emit=defineEmits<{authenticated:[payload:{token:string;user:User}]}>()
const tab=ref<'login'|'register'|'reset'>('login'),busy=ref(false),smsBusy=ref(false),countdown=ref(0),error=ref('')
const loginForm=ref<FormInstance>(),registerForm=ref<FormInstance>(),resetForm=ref<FormInstance>()
const login=reactive({account:'',password:''})
const reg=reactive({phone:'',smsCode:'',name:'',org:'',password:'',confirm:''})
const reset=reactive({phone:'',smsCode:'',password:'',confirm:''})
let timer:number|undefined
function clearCountdown(){if(timer!==undefined){window.clearInterval(timer);timer=undefined}}
function startCountdown(){clearCountdown();countdown.value=60;timer=window.setInterval(()=>{countdown.value-=1;if(countdown.value<=0)clearCountdown()},1000)}
function switchTab(next:'login'|'register'|'reset'){tab.value=next;error.value='';login.password='';reg.password='';reg.confirm='';reset.password='';reset.confirm='';if(next==='reset'&&/^1[3-9]\d{9}$/.test(login.account.trim()))reset.phone=login.account.trim()}
async function sendCode(scene:'register'|'reset'){
  const phone=scene==='register'?reg.phone.trim():reset.phone.trim()
  if(!/^1[3-9]\d{9}$/.test(phone)){error.value='请先填写正确的 11 位手机号';return}
  smsBusy.value=true;error.value=''
  try{
    const r=await post<{message?:string}>('/auth/sms/send',{phone,scene})
    ElMessage.success(r.message||'验证码已发送，请注意查收')
    startCountdown()
  }catch(e){error.value=(e as Error).message}finally{smsBusy.value=false}
}
async function submitLogin(){
  if(!await loginForm.value?.validate().catch(()=>false))return
  busy.value=true;error.value=''
  try{
    const r=await post<{token:string;user:User}>('/auth/login',{username:login.account.trim(),password:login.password})
    if(r.user.role==='admin')throw new Error('管理员账号请使用独立后台入口 /admin 登录')
    login.password='';emit('authenticated',r)
  }catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
async function submitRegister(){
  if(!await registerForm.value?.validate().catch(()=>false))return
  if(reg.password!==reg.confirm){error.value='两次填写的密码不一致';return}
  busy.value=true;error.value=''
  try{
    const r=await post<{token:string;user:User}>('/auth/register',{phone:reg.phone,sms_code:reg.smsCode,name:reg.name.trim(),org:reg.org.trim(),password:reg.password})
    emit('authenticated',r)
  }catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
async function submitReset(){
  if(!await resetForm.value?.validate().catch(()=>false))return
  if(reset.password!==reset.confirm){error.value='两次填写的密码不一致';return}
  busy.value=true;error.value=''
  try{
    await post('/auth/reset-password',{phone:reset.phone,sms_code:reset.smsCode,new_password:reset.password})
    ElMessage.success('密码已重置，请使用新密码登录')
    login.account=reset.phone
    switchTab('login')
  }catch(e){error.value=(e as Error).message}finally{busy.value=false}
}
const registerConfirmRule:FormItemRule={validator:(_rule,value,callback)=>{if(!value)callback(new Error('请再次填写密码'));else if(value!==reg.password)callback(new Error('两次填写的密码不一致'));else callback()},trigger:'blur'}
const resetConfirmRule:FormItemRule={validator:(_rule,value,callback)=>{if(!value)callback(new Error('请再次填写新密码'));else if(value!==reset.password)callback(new Error('两次填写的密码不一致'));else callback()},trigger:'blur'}
onBeforeUnmount(clearCountdown)
</script>
<template>
<div class="login-page">
  <div class="login-story">
    <div class="brand"><span class="brand-mark"><el-icon size="25"><Crop/></el-icon></span><div>农知行<small>NONGZHIXING</small></div></div>
    <el-tag type="success" style="margin-top:30px">智能管理惠农平台 · PC / 手机</el-tag>
    <h1>种得有依据，<br/>卖得有参考。</h1>
    <p>连接地块、生长、环境与市场。用完整的生产记录和可审核的智能建议，辅助科学种植与产销协同。</p>
    <div class="tags" style="margin-top:26px"><el-tag>全周期种植</el-tag><el-tag>病虫害初筛</el-tag><el-tag>市场与产销</el-tag></div>
  </div>
  <section class="login-card auth-card">
    <div class="auth-tabs" role="tablist" aria-label="登录或注册">
      <button type="button" role="tab" :aria-selected="tab==='login'" :class="{active:tab==='login'}" @click="switchTab('login')">登录</button>
      <button type="button" role="tab" :aria-selected="tab==='register'" :class="{active:tab==='register'}" @click="switchTab('register')">注册</button>
    </div>
    <h2>{{tab==='login'?'登录农业工作台':tab==='register'?'注册经营主体账号':'找回密码'}}</h2>
    <p class="auth-subtitle">{{tab==='login'?'使用手机号或已有账号登录':tab==='register'?'短信验证手机号后创建账号':'通过手机号短信验证码重置登录密码'}}</p>
    <el-form v-if="tab==='login'" ref="loginForm" :model="login" label-position="top" @submit.prevent="submitLogin">
      <el-form-item label="手机号 / 账号" prop="account" :rules="[{required:true,message:'请填写手机号或账号',trigger:'blur'}]">
        <el-input v-model="login.account" placeholder="请输入手机号" inputmode="tel" autocomplete="username" @keyup.enter="submitLogin"/>
      </el-form-item>
      <el-form-item label="密码" prop="password" :rules="[{required:true,message:'请填写密码',trigger:'blur'}]">
        <el-input v-model="login.password" placeholder="请输入登录密码" type="password" show-password autocomplete="current-password" @keyup.enter="submitLogin"/>
      </el-form-item>
      <el-alert v-if="error" :title="error" type="error" :closable="false" style="margin-bottom:18px"/>
      <el-button type="primary" :loading="busy" style="width:100%;height:44px" @click="submitLogin">登录工作台</el-button>
      <button type="button" class="auth-link" @click="switchTab('reset')">忘记密码？</button>
    </el-form>
    <el-form v-else-if="tab==='register'" ref="registerForm" :model="reg" label-position="top" @submit.prevent="submitRegister">
      <el-form-item label="手机号" prop="phone" :rules="[{required:true,message:'请填写手机号',trigger:'blur'},{pattern:/^1[3-9]\d{9}$/,message:'请输入正确的 11 位手机号',trigger:'blur'}]">
        <el-input v-model="reg.phone" placeholder="请输入 11 位手机号" maxlength="11" inputmode="tel" autocomplete="tel"/>
      </el-form-item>
      <el-form-item label="短信验证码" prop="smsCode" :rules="[{required:true,message:'请填写短信验证码',trigger:'blur'},{pattern:/^\d{6}$/,message:'请输入 6 位数字验证码',trigger:'blur'}]">
        <div class="sms-row"><el-input v-model="reg.smsCode" placeholder="6 位验证码" maxlength="6" inputmode="numeric" autocomplete="one-time-code"/><el-button plain :loading="smsBusy" :disabled="countdown>0" @click="sendCode('register')">{{countdown>0?`${countdown}s 后重发`:'获取验证码'}}</el-button></div>
      </el-form-item>
      <el-form-item label="姓名 / 主体名称" prop="name" :rules="[{required:true,message:'请填写姓名或主体名称',trigger:'blur'}]">
        <el-input v-model="reg.name" placeholder="例如 张三 / 青禾合作社" maxlength="64" autocomplete="name"/>
      </el-form-item>
      <el-form-item label="农场 / 合作社（选填）" prop="org">
        <el-input v-model="reg.org" placeholder="不填则使用上面的名称" maxlength="64" autocomplete="organization"/>
      </el-form-item>
      <el-form-item label="设置密码" prop="password" :rules="[{required:true,message:'请设置密码',trigger:'blur'},{min:8,message:'密码至少 8 个字符',trigger:'blur'}]">
        <el-input v-model="reg.password" placeholder="至少 8 个字符" type="password" show-password maxlength="128" autocomplete="new-password"/>
      </el-form-item>
      <el-form-item label="确认密码" prop="confirm" :rules="[registerConfirmRule]">
        <el-input v-model="reg.confirm" placeholder="再次输入密码" type="password" show-password maxlength="128" autocomplete="new-password" @keyup.enter="submitRegister"/>
      </el-form-item>
      <el-alert v-if="error" :title="error" type="error" :closable="false" style="margin-bottom:18px"/>
      <el-button type="primary" :loading="busy" style="width:100%;height:44px" @click="submitRegister">注册并登录</el-button>
    </el-form>
    <el-form v-else ref="resetForm" :model="reset" label-position="top" @submit.prevent="submitReset">
      <el-form-item label="注册手机号" prop="phone" :rules="[{required:true,message:'请填写手机号',trigger:'blur'},{pattern:/^1[3-9]\d{9}$/,message:'请输入正确的 11 位手机号',trigger:'blur'}]">
        <el-input v-model="reset.phone" placeholder="请输入注册时使用的手机号" maxlength="11" inputmode="tel" autocomplete="tel"/>
      </el-form-item>
      <el-form-item label="短信验证码" prop="smsCode" :rules="[{required:true,message:'请填写短信验证码',trigger:'blur'},{pattern:/^\d{6}$/,message:'请输入 6 位数字验证码',trigger:'blur'}]">
        <div class="sms-row"><el-input v-model="reset.smsCode" placeholder="6 位验证码" maxlength="6" inputmode="numeric" autocomplete="one-time-code"/><el-button plain :loading="smsBusy" :disabled="countdown>0" @click="sendCode('reset')">{{countdown>0?`${countdown}s 后重发`:'获取验证码'}}</el-button></div>
      </el-form-item>
      <el-form-item label="新密码" prop="password" :rules="[{required:true,message:'请填写新密码',trigger:'blur'},{min:8,message:'密码至少 8 个字符',trigger:'blur'}]">
        <el-input v-model="reset.password" placeholder="至少 8 个字符" type="password" show-password maxlength="128" autocomplete="new-password"/>
      </el-form-item>
      <el-form-item label="确认新密码" prop="confirm" :rules="[resetConfirmRule]">
        <el-input v-model="reset.confirm" placeholder="再次输入新密码" type="password" show-password maxlength="128" autocomplete="new-password" @keyup.enter="submitReset"/>
      </el-form-item>
      <el-alert v-if="error" :title="error" type="error" :closable="false" style="margin-bottom:18px"/>
      <el-button type="primary" :loading="busy" style="width:100%;height:44px" @click="submitReset">重置密码</el-button>
      <button type="button" class="auth-link" @click="switchTab('login')">返回登录</button>
    </el-form>
    <div class="demo-box">体验账号：<strong>13800000001</strong> / <strong>demo123</strong><br/>管理员账号请使用独立后台入口登录。</div>
    <a class="auth-link" href="/expert">农业专家登录</a>
  </section>
</div>
</template>
