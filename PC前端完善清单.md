# 农知行智慧农业平台 · PC 前端完善清单

> 审查日期：2026-11-30
> 范围：`nongzhixing/qian/src`（Vue 3 + TS + Element Plus），**不含小程序、不含后端**
> 说明：**只审查、未修改代码**。分值越高越建议优先处理（满分 10 分）。

---

## 总览

PC 前端主体功能是**真实可用的**：登录、三角色看板、26 个业务台账的增删改查+CSV 导出、GIS 地块、天气、附件、AI 助手、9 个答辩专项页都接了真实后端。没有"点击弹出开发中"这种空壳。

但确实还有 **4 处功能没做完** 和 **一批交互/校验缺陷**，按类型分布：

| 类型 | 数量 | 影响 |
|---|---|---|
| 功能缺口（真没做完） | 4 处 | 其中 AI 照片诊断是整条链路断掉 |
| 表单校验与交互缺陷 | 6 处 | 能存脏数据、误报错误、登录被踢 |
| 列表/展示不完善 | 3 处 | 数据超限静默丢弃、文案失真 |
| 代码质量小瑕疵 | 4 处 | 不影响使用，可顺手清理 |

---

## 一、真的没做完的功能（优先处理）

### 1. AI 助手页的照片诊断整条链路是死代码 — 8 分
`src/views/AIAssistant.vue`

- `:9` 分析类型下拉 `kinds` 只有 chat/farm/planting/market 四项，**没有 `diagnosis`（照片诊断）**。
- `:13` 定义了 `chooseFile()`（含图片类型、10MB 校验、FileReader 转 base64），但**模板里没有任何 `<input type="file">` 绑定它**——全文件只有定义处出现一次，`image` 永远是空串。
- `:14` 的 `if(kind==='diagnosis'&&!image)` 分支因此永远不可达。

**后果**：README 宣称的 AI 照片分析，在"农业智能助手"页完全用不了。照片分析实际只在 `PlantingFlow.vue`（地块照片分析）里可用，普通作物拍照诊断没有入口。

**建议**：要么在 `:18` 的表单里补一个 `<input type="file" accept="image/*" @change="chooseFile">` 并把 `diagnosis` 加进 `kinds`；要么把这段死代码删掉、明确引导用户去种植流程页，别留半成品。

### 2. 作物与种植方案页是静态占位 — 7 分
`src/views/Crops.vue`

- `:9` `stages` 按作物大类返回固定数组，8 大类点开抽屉看到的都是同一组写死阶段文案，与具体作物无关。
- `:12` 页面自己声明"当前为阶段字段模板，不是具体作物的栽培处方"，唯一实质操作是 `emit('ask')` 跳 AI 助手。
- `:11` "8 大类、64 种作物"是写死文案。

**建议**：接后端 `/api/crop-guides`（已有静态资料接口）展示番茄/黄瓜/水稻的真实提纲与来源链接；没接之前，把"查看阶段与方案"按钮文案改成"阶段字段模板"，避免误导。

### 3. 备份与恢复页只有一段文字 — 6 分
`src/App.vue:34,48`

- 菜单里"备份与恢复说明"点开只有一个 `el-alert` 文字提示，没有任何操作。
- 更关键：`extraPages` 里的 `reports`、`notifications`、`files` 三项是**不可达死代码**——`defenseSections` 已包含 `reports`/`notifications`，`files` 又有独立的 `<Files>` 分支，所以 `extraPages` 实际只有 `backup` 会显示。

**注**：真正的备份能力由根目录 `备份数据.ps1` 提供。建议把网页这页改成"跳转到脚本说明"或直接删掉死代码。

### 4. 路由架构是空壳实现 — 6 分
`src/main.ts:9`

- 全局只注册一条 `/:pathMatch(.*)*` 通配路由，组件是空 `<div />`。
- 没有具名路由、组件映射、路由守卫、404 页、懒加载；页面切换完全靠 `App.vue:48` 手写 `v-if` 链。
- 另 `:6` 仍 `import 'ol/ol.css'`（OpenLayers 遗留样式），地图早已切高德，属冗余依赖。

**建议**：课程项目可保留（功能不受影响）；若要长期维护，建议改成正规路由表。至少把 `ol.css` 那行删掉。

---

## 二、表单校验与交互缺陷

### 5. 环境阈值规则不校验"下限 ≤ 上限" — 7 分
`src/views/DefenseWorkbench.vue:17,47`

- 三组阈值（温度/湿度/土壤湿度）的 min/max 只做了必填校验，`rule` 里没有任何 lower≤upper 的约束。
- 可以保存"下限 40℃、上限 10℃"这种非法区间，后端也不会拦截，规则永远不触发还看不出原因。

**建议**：加自定义校验器，或保存前置判断三组 min≤max。

### 6. 订单数量/单价无必填校验，单价可为 0 — 6 分
`src/views/Inventory.vue:17`

- `order.quantity`、`order.price` 没有 `prop`/`rules`，单价 `:min="0"` 允许 0，数量也没校验是否 ≤ 可用库存。
- 库存表单 `stock.quantity` 同样无必填规则（靠 `el-input-number` 默认值兜底）。

**建议**：单价 `:min="0.01"`；数量加 `required` 且校验不超过所选批次的 `available`。

### 7. 管理员重置密码无二次确认密码 — 6 分
`src/views/Admin.vue:12,16`

- 只有一个 `resetPassword` 输入框，仅 `length<8` 手工判断，没有"确认新密码"、没有 `ElMessageBox` 二次确认。
- 管理员误点即可改掉他人密码，且无确认密码无法防手滑输错。

**建议**：加确认密码字段并校验一致，操作前弹二次确认框。（用户自己改密码的 `account` 页反而做了确认，见 `DefenseWorkbench.vue:54`，这里不一致。）

### 8. 附件上传没有前端大小校验 — 5 分
`src/views/Files.vue:8,11`

- 界面写"单文件最大 10 MB"，但 `upload()` 只校验了文件存在，没校验大小/类型，全靠后端拒绝后再报错。

**建议**：上传前判断 `f.size<=10*1024*1024`，与提示保持一致。

### 9. "取消"操作被误报为错误 — 5 分
`src/views/Knowledge.vue:57-62`、`src/views/PlantingFlow.vue:43`

- 两处 `remove()`/`reject()` 都用 `try{await ElMessageBox.confirm(...);...}catch(e){ElMessage.error(e.message)}`，用户点"取消"时 `confirm` 抛 `Error('cancel')` 也被当成错误弹红条。

**建议**：判断 `e==='cancel'||e?.message==='cancel'` 时直接 return，不报错。

### 10. 健康检查失败会把刚登录的用户踢下线 — 6 分
`src/App.vue:35,41`

- `bootstrap()` 连续调用 `/modules` 和 `/health`，但函数内无 try/catch；`login()` 和 `onMounted()` 的 try 把它整个包住。
- 后果：`/health` 只要返回非 200（Redis 或模型配置异常），就会被外层 catch 判定为登录失败 → `logout()`，用户密码明明对了却被踢回登录页。

**建议**：`bootstrap()` 内部各自 try/catch，`/health` 失败只降级显示状态标签，不影响登录态。

---

## 三、列表与展示不完善

### 11. 多个表格无分页/空状态 — 4 分
- `Files.vue:11`：附件表无 `empty-text`、无分页。
- `AIAssistant.vue:20`：历史分析记录全量渲染，无分页。
- `DefenseWorkbench.vue:47,49,51,52`：规则表、采收表、溯源表、待办表均无分页。

**注**：`Records.vue:25` 的通用台账是有分页的，做得对；问题集中在专项页。

### 12. 地块数超过 200 会静默丢弃 — 5 分
`src/views/FarmMap.vue:14`

- `/records/lands?size=200` 写死上限，超过 200 个地块直接不显示且无提示，GIS 一张图会漏数据。

**建议**：加分页或把上限提示出来。

### 13. 硬编码文案与常量 — 4 分
- `Knowledge.vue:84`"96 条农业知识档案"、`Crops.vue:11`"64 种作物"、`AIAssistant.vue:17` 顶部 `qwen3.5-omni-plus` 静态标签——都可能与实际配置不符。
- `DefenseWorkbench.vue:15` 销售测算默认 `estimateQty=100`；`Weather.vue:7` 默认杭州坐标且不记住上次查询位置。

---

## 四、代码质量小瑕疵（可顺手清理）

| # | 位置 | 问题 | 分值 |
|---|---|---|---|
| 14 | `Weather.vue:12`、`Dashboard.vue:18` | `as never` 强转绕过类型检查 | 3 |
| 15 | `flow-schema.ts:2-8`、`defense-schema.ts:2-4` | `required` 统一用 `trigger:'blur'`，对 `el-select`/`el-input-number` 体验不一致，建议按控件类型区分 | 3 |
| 16 | `Chart.vue:7` | `deep:true` + `setOption(v,true)` 全量替换，大数据量重绘开销偏高 | 3 |
| 17 | `amap-sdk.ts`、`amap-coordinates.mjs` | 事件回调类型写成 `()=>void` 丢失参数；`.mjs` 里 `gcjToWgs` 返回 `number[]` 被当 `Point` 用，类型不安全（README 已声明为近似转换，可接受） | 3 |

---

## 五、做得好的地方（不用改）

- `Records.vue`：通用台账有完整分页、详情抽屉、乐观锁版本号、CSV 导出，字段按 `ModuleSpec` 动态渲染，是前端最扎实的部分。
- `Dashboard.vue`：三角色看板用不同指标与图表，逻辑清晰。
- `DefenseWorkbench.vue`：9 个答辩专项页全部接真实接口，AI 结果展示引用来源、待确认状态、人工确认流程完整。
- 演示样本全程用 `el-tag` 标注（"演示"/"用户录入"），符合 README 的口径。
- 全前端无 `alert('开发中')` 式占位，所有 `@click` 都绑定到已定义方法。

---

## 六、建议处理顺序

| 顺序 | 事项 | 分值 |
|---|---|---|
| 1 | AI 助手照片诊断：补上传控件 + 加 diagnosis 选项（或删死代码） | 8 |
| 2 | 环境阈值加 min≤max 校验 | 7 |
| 3 | 作物方案页接 `/api/crop-guides` 或改文案 | 7 |
| 4 | `/health` 失败不再踢用户下线 | 6 |
| 5 | 管理员重置密码加确认密码 + 二次确认 | 6 |
| 6 | 订单数量/单价校验 | 6 |
| 7 | 备份页死代码清理 | 6 |
| 8 | 取消操作误报、附件大小校验、地块 200 上限 | 4–5 |
| 9 | 路由表重构、硬编码文案、类型小瑕疵 | 3–4 |

> 提醒：按项目约定，动手前请**从 main 切独立 feature 分支**，不要直接在 main 上改。
