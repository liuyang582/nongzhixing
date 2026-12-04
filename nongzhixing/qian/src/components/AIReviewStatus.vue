<script setup lang="ts">
import type {AIJob} from '../api'

defineProps<{job: AIJob}>()
</script>

<template>
  <el-alert v-if="job.status==='待专家确认'" title="已提交农业专家审核，审核结果会更新到这里。" type="warning" :closable="false"/>
  <section v-else-if="job.result.expert_review" class="timeline-note" aria-label="农业专家审核意见">
    <el-tag :type="job.result.expert_review.decision==='approve'?'success':'danger'">
      {{job.result.expert_review.decision==='approve'?'专家审核通过':'专家未通过'}}
    </el-tag>
    <p class="muted">{{job.result.expert_review.expert}} · {{job.result.expert_review.reviewed_at.slice(0,19).replace('T',' ')}}</p>
    <div class="prewrap">{{job.result.expert_review.comment}}</div>
  </section>
</template>
