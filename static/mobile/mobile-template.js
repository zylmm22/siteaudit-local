/* SiteAudit Local · 手机端根组件模板（模板字符串由 Vue 运行时编译器编译） */
(function () {
  const M = window.SiteAuditMobile;
  M.options.template = `
  <div class="m-app" :class="{ 'is-offline': !online, 'has-overlay': finishOpen || sigOpen || connectOpen || !!previewPhoto }">
    <header class="m-topbar compact">
      <div class="m-topbar-row">
        <div class="m-top-id" :title="offlineReady ? '已离线就绪：页面已缓存，任务已存入本机 IndexedDB' : '尚未缓存离线页面，请使用 HTTPS 打开并刷新'" role="status" :aria-label="offlineReady ? '离线就绪，当前任务 ' + (record ? record.meta.record_id : '') : '尚未缓存离线页面，请使用 HTTPS 打开并刷新'">
          <span class="m-top-dot" :class="{ ready: offlineReady }" aria-hidden="true"></span>
          <span class="m-top-seal" aria-hidden="true">审</span>
          <b class="m-top-rid">{{ record ? record.meta.record_id : 'SiteAudit Local' }}</b>
        </div>
        <div class="m-top-stats" v-if="record">
          <span class="m-top-pill" :title="'已检检查项 ' + doneItems + ' / ' + items.length"><small>进度</small><b>{{ doneItems }}/{{ items.length }}</b></span>
          <span class="m-top-pill score" :title="'当前得分 / 满分'"><small>得分</small><b>{{ totalScore }}</b><i>/{{ maxTotalScore }}</i></span>
        </div>
        <button type="button" class="m-fetch-btn compact" @click="openConnect" title="连接 PC 获取 / 更新任务" aria-label="连网：连接 PC 获取或更新任务"><m-icon name="wifi" :size="15"/><span>连网</span></button>
      </div>
    </header>

    <main class="m-main">
      <div v-if="!booted" class="m-splash"><span class="m-spinner"></span><p>正在载入本机离线数据…</p></div>

      <div v-else-if="dbError" class="m-card m-error-card">
        <m-icon name="alert" :size="30"/><h2>本机离线数据库不可用</h2><p>{{ dbError }}</p>
      </div>

      <template v-else>
        <!-- 未加载任务：欢迎页 -->
        <section v-if="!record" class="m-welcome">
          <div class="m-hero">
            <div class="m-hero-eyebrow">OFFLINE INSPECTION</div>
            <h1>现场检查<br><span>离线采集端</span></h1>
            <p>连接 PC 获取任务后，可完全断网打分、拍照、签字，最后回传或导出数据包。</p>
          </div>
          <div class="m-card m-connect-card">
            <button class="m-btn primary big full" @click="openConnect"><m-icon name="wifi" :size="21"/>连网获取 PC 任务</button>
            <p class="m-hint">用手机相机扫描 PC 主控台上的二维码会自动打开本页并拉取任务；也可粘贴任务链接或输入记录编号。</p>
          </div>
          <div class="m-card" v-if="tasks.length">
            <div class="m-section-head"><h2>本机已缓存任务</h2><span>{{ tasks.length }} 个</span></div>
            <button class="m-task-item" v-for="t in tasks" :key="t.record_id" @click="openCached(t.record_id)">
              <div class="m-task-item-main">
                <div class="m-task-item-top"><strong>{{ t.record_id }}</strong><span class="m-badge" :class="{ dirty: t.dirty }">{{ t.dirty ? '待回传' : (t.synced_at ? '已回传' : '本机缓存') }}</span></div>
                <p>{{ t.meta.document_title || t.meta.title_prefix || '工序 / 部门' }} · 得分 {{ t.meta.total_score }}/{{ t.meta.max_total_score }} · {{ fmtTime(t.updated_at) }} 更新</p>
              </div>
              <span class="m-chev">›</span>
            </button>
          </div>
          <div class="m-card m-guide-card">
            <h3><m-icon name="info" :size="17"/>离线使用提示</h3>
            <ul>
              <li>首次请通过 PC 弹窗中的 HTTPS 地址打开，并按提示信任本地证书；</li>
              <li>顶部状态变为“已离线就绪”后，开启飞行模式也能完整使用；</li>
              <li>所有勾选、打分、文字和照片都会实时写入本机 IndexedDB。</li>
            </ul>
          </div>
        </section>

        <!-- 已加载任务：现场检查 -->
        <template v-else>
          <div v-if="!swReady && swMessage && !swTipDismissed" class="m-sw-tip" :class="{ expanded: swTipExpanded }" role="status" :title="swMessage">
            <m-icon name="alert" :size="14"/>
            <button type="button" class="m-sw-tip-text" :aria-expanded="swTipExpanded ? 'true' : 'false'" :aria-label="swTipExpanded ? '收起离线缓存提示' : '展开离线缓存提示'" @click="swTipExpanded = !swTipExpanded"><span>{{ swMessage }}</span></button>
            <button type="button" class="m-sw-tip-close" aria-label="关闭离线缓存提示" @click="dismissSwTip"><m-icon name="x" :size="12"/></button>
          </div>

          <section class="m-card m-task-card compact">
            <div class="m-task-card-top">
              <h1 class="m-task-title" :title="taskTitle">{{ taskTitle }}</h1>
              <span v-if="taskMeta && taskMeta.dirty" class="m-save-state dirty">待回传</span>
            </div>
            <div class="m-task-meta">
              <span><m-icon name="calendar" :size="12"/>{{ record.meta.check_date }}</span>
              <span><m-icon name="user" :size="12"/>受检：{{ record.meta.title_prefix || record.meta.template_name || '工序 / 部门' }}</span>
              <span v-if="prevNcs.length"><m-icon name="alert" :size="12"/>上期遗留 {{ prevNcs.length }} 条</span>
            </div>
          </section>

          <!-- 上期遗留 NC 复查专区 -->
          <section v-if="prevNcs.length" class="m-card m-prev-card">
            <button type="button" class="m-prev-head" :aria-expanded="prevOpen ? 'true' : 'false'" aria-controls="mPrevList" @click="prevOpen = !prevOpen">
              <span class="m-prev-icon" aria-hidden="true"><m-icon name="refresh" :size="20"/></span>
              <div class="m-prev-title"><h2>上期未闭环问题复查（{{ prevNcs.length }}条）</h2><p>已复查 {{ prevDoneCount }} / {{ prevNcs.length }} 条 · 点击逐条核对并拍照记录</p></div>
              <span class="m-chev" :class="{ open: prevOpen }" aria-hidden="true">⌄</span>
            </button>
            <div class="m-prev-list" id="mPrevList" v-show="prevOpen">
              <article class="m-prev-item" v-for="p in prevNcs" :key="p.nc_id">
                <div class="m-prev-top">
                  <span class="m-nc-id">{{ p.nc_id }}</span>
                  <span class="m-sev" :class="'sev-' + sevClass(p.severity)">{{ p.severity }}</span>
                  <span class="m-prev-dept">{{ p.resp_dept || '—' }} / {{ p.resp_person || '—' }}</span>
                </div>
                <p class="m-prev-desc">{{ p.description || '（未填写描述）' }}</p>
                <p class="m-prev-origin" v-if="p.rectification && p.rectification.measures">上期整改：{{ p.rectification.measures }}<span v-if="p.rectification.finish_date">（{{ p.rectification.finish_date }}）</span></p>
                <p class="m-prev-origin" v-if="p.due_date">原整改期限：{{ p.due_date }}</p>
                <div class="m-prev-actions" role="group" :aria-label="p.nc_id + ' 本次现场复查结论'">
                  <button type="button" class="m-choice green" :aria-pressed="p.onsite_review.result === 'closed' ? 'true' : 'false'" :class="{ active: p.onsite_review.result === 'closed' }" @click="setPrevResult(p, 'closed')"><span class="m-radio" aria-hidden="true"></span>已落实整改</button>
                  <button type="button" class="m-choice red" :aria-pressed="p.onsite_review.result === 'open' ? 'true' : 'false'" :class="{ active: p.onsite_review.result === 'open' }" @click="setPrevResult(p, 'open')"><span class="m-radio" aria-hidden="true"></span>仍未落实</button>
                </div>
                <input class="m-input m-prev-note" v-model="p.onsite_review.note" :aria-label="p.nc_id + ' 复查说明（选填）'" placeholder="复查说明（选填）" @input="onPrevNote(p)">
                <div class="m-photo-row" v-if="p.onsite_review.photos && p.onsite_review.photos.length">
                  <div class="m-thumb" v-for="ph in p.onsite_review.photos" :key="ph.id">
                    <img :src="photoUrl(ph)" :alt="ph.filename" role="button" tabindex="0" :aria-label="'预览照片 ' + ph.filename" @click="preview(ph)" @keydown.enter.prevent="preview(ph)" @keydown.space.prevent="preview(ph)">
                    <button type="button" :aria-label="'移除照片 ' + ph.filename" @click="removePrevPhoto(p, ph)"><m-icon name="x" :size="12"/></button>
                  </div>
                </div>
                <label class="m-photo-btn" :class="{ busy: photoBusy }" role="button" tabindex="0" :aria-disabled="photoBusy ? 'true' : 'false'" :aria-label="'为 ' + p.nc_id + ' 拍照记录复查情况，当前 ' + ((p.onsite_review.photos || []).length) + ' 张'" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
                  <input type="file" accept="image/*" capture="environment" multiple tabindex="-1" :disabled="photoBusy" @change="onPrevPhoto($event, p)">
                  <m-icon name="camera" :size="18"/>拍照记录（{{ (p.onsite_review.photos || []).length }} 张）
                </label>
              </article>
            </div>
          </section>

          <!-- 核心检查项列表 -->
          <div class="m-list-head">
            <div><h2>检查项目</h2><p>{{ items.length }} 项 · {{ totalSubs }} 个核查点</p></div>
            <button type="button" class="m-link-btn" @click="toggleAll">{{ allCollapsed ? '全部展开' : '全部收起' }}</button>
          </div>

          <div class="m-item-list">
            <article class="m-item" v-for="item in items" :key="item.item_no" :class="['is-' + itemStatus(item), { open: !isCollapsed(item) }]">
              <div class="m-item-head" role="button" tabindex="0" :aria-expanded="!isCollapsed(item) ? 'true' : 'false'" :aria-label="'检查项 ' + item.item_no + '，' + itemStatusLabel(item) + '，得分 ' + item.score + ' / ' + item.max_score + '，' + (isCollapsed(item) ? '点击展开' : '点击收起')" @click="toggleItem(item)" @keydown.enter.self.prevent="toggleItem(item)" @keydown.space.self.prevent="toggleItem(item)">
                <div class="m-item-no" aria-hidden="true">{{ String(item.item_no).padStart(2, '0') }}</div>
                <div class="m-item-title">
                  <div><h3>检查项 {{ item.item_no }}</h3><span class="m-status-tag" :class="'is-' + itemStatus(item)">{{ itemStatusLabel(item) }}</span></div>
                  <p><span class="m-item-group" v-if="item.section || item.category">{{ item.section ? item.section + ' · ' : '' }}{{ item.category }} · </span>{{ item.sub_items.length }} 个核查子问题</p>
                </div>
                <div class="m-item-score" aria-hidden="true"><span>得分</span><b>{{ item.score }}</b><small>/ {{ item.max_score }}</small></div>
                <span class="m-chev" :class="{ open: !isCollapsed(item) }" aria-hidden="true">⌄</span>
              </div>

              <div class="m-item-body" v-show="!isCollapsed(item)">
                <div class="m-score-row">
                  <span class="m-score-label" aria-hidden="true">大项分值</span>
                  <div class="m-score-chips" v-if="item.max_score <= 10" role="group" :aria-label="'检查项 ' + item.item_no + ' 大项分值，满分 ' + item.max_score">
                    <button type="button" v-for="n in scoreOptions(item)" :key="n" :class="{ active: Number(item.score) === n }" :aria-pressed="Number(item.score) === n ? 'true' : 'false'" :aria-label="n + ' 分'" @click="setScore(item, n)">{{ n }}</button>
                  </div>
                  <input v-else class="m-input m-score-input" type="number" min="0" :max="item.max_score" :value="item.score" :aria-label="'检查项 ' + item.item_no + ' 大项分值，满分 ' + item.max_score" @change="onScoreInput(item, $event)">
                  <button type="button" class="m-allpass" @click="allPass(item)"><m-icon name="check" :size="15"/>全选符合</button>
                </div>

                <div class="m-sub" v-for="sub in item.sub_items" :key="sub.sub_id" :class="'sub-' + sub.status">
                  <div class="m-sub-top">
                    <span class="m-sub-id">{{ sub.sub_id }}</span>
                    <p class="m-sub-text">{{ sub.text }}</p>
                  </div>
                  <div class="m-sub-actions" role="group" :aria-label="'子问题 ' + sub.sub_id + ' 判定'">
                    <button type="button" class="m-judge pass" :class="{ active: sub.status === 'pass' }" :aria-pressed="sub.status === 'pass' ? 'true' : 'false'" @click="setSub(item, sub, 'pass')"><m-icon name="check" :size="18"/>符合</button>
                    <button type="button" class="m-judge fail" :class="{ active: sub.status === 'fail' }" :aria-pressed="sub.status === 'fail' ? 'true' : 'false'" @click="setSub(item, sub, 'fail')"><m-icon name="x" :size="18"/>不符合</button>
                    <button type="button" class="m-judge na" :class="{ active: sub.status === 'na' }" :aria-pressed="sub.status === 'na' ? 'true' : 'false'" @click="setSub(item, sub, 'na')">不适用</button>
                  </div>

                  <!-- 自动关联的精简 NC 卡片 -->
                  <div class="m-nc" v-for="nc in ncsForSub(item, sub)" :key="nc.nc_id">
                    <div class="m-nc-head">
                      <span class="m-nc-id">{{ nc.nc_id }}</span>
                      <span class="m-nc-state" :class="'state-' + (nc.review && nc.review.decision || 'pending')">{{ ncStatus(nc) }}</span>
                    </div>
                    <label class="m-label" :for="'mNcDesc-' + nc.nc_id">不符合情况描述</label>
                    <textarea :id="'mNcDesc-' + nc.nc_id" class="m-textarea" rows="3" v-model="nc.description" placeholder="描述现场不符合事实，可使用输入法语音转文字…" @input="onNcInput(item, nc)"></textarea>
                    <div class="m-sev-row">
                      <span class="m-label-inline" :id="'mSevLabel-' + nc.nc_id">严重程度</span>
                      <div class="m-sev-chips" role="group" :aria-labelledby="'mSevLabel-' + nc.nc_id">
                        <button type="button" v-for="s in ['一般', '严重', '观察项']" :key="s" :class="{ active: nc.severity === s }" :aria-pressed="nc.severity === s ? 'true' : 'false'" @click="setNcSeverity(item, nc, s)">{{ s }}</button>
                      </div>
                    </div>
                    <div class="m-field-head"><span class="m-label">现场拍照留证</span><span class="m-count" v-if="nc.photos_before.length">{{ nc.photos_before.length }} 张</span></div>
                    <div class="m-photo-row" v-if="nc.photos_before.length">
                      <div class="m-thumb" v-for="ph in nc.photos_before" :key="ph.id">
                        <img :src="photoUrl(ph)" :alt="ph.filename" role="button" tabindex="0" :aria-label="'预览照片 ' + ph.filename" @click="preview(ph)" @keydown.enter.prevent="preview(ph)" @keydown.space.prevent="preview(ph)">
                        <button type="button" :aria-label="'移除照片 ' + ph.filename" @click="removeNcPhoto(item, nc, 'before', ph)"><m-icon name="x" :size="12"/></button>
                      </div>
                    </div>
                    <label class="m-photo-btn primary" :class="{ busy: photoBusy }" role="button" tabindex="0" :aria-disabled="photoBusy ? 'true' : 'false'" :aria-label="'为 ' + nc.nc_id + ' 拍照留证，可连续拍多张'" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
                      <input type="file" accept="image/*" capture="environment" multiple tabindex="-1" :disabled="photoBusy" @change="onNcPhoto($event, item, nc)">
                      <m-icon name="camera" :size="20"/>{{ photoBusy ? '正在压缩保存照片…' : '拍照留证（可连续拍多张）' }}
                    </label>
                    <div class="m-form-grid">
                      <label><span class="m-label">责任部门</span><input class="m-input" v-model="nc.resp_dept" placeholder="如：品质部" @input="onNcInput(item, nc)"></label>
                      <label><span class="m-label">责任人</span><input class="m-input" v-model="nc.resp_person" placeholder="姓名" @input="onNcInput(item, nc)"></label>
                      <label class="span2"><span class="m-label">整改截止日期</span><input class="m-input" type="date" v-model="nc.due_date" @input="onNcInput(item, nc)"></label>
                    </div>
                    <div class="m-quick-dates">
                      <span>快捷期限</span>
                      <button type="button" v-for="d in quickDates" :key="d.days" @click="setDue(nc, d.days)">{{ d.label }}</button>
                    </div>
                  </div>
                </div>

                <div class="m-item-summary" v-if="item.record_summary"><span>记录汇总</span><p>{{ item.record_summary }}</p></div>
              </div>
            </article>
          </div>

          <!-- 多方触屏手写签名 -->
          <section class="m-card m-sign-card">
            <div class="m-section-head">
              <div><h2>现场签字确认</h2><p>签完后自动横向排列，可旋转手机横屏签名</p></div>
              <span class="m-signed-count">已签 {{ signedCount }} 人</span>
            </div>
            <div class="m-sign-grid">
              <div class="m-sign-slot" v-for="group in signGroups" :key="group.role" :class="{ signed: group.entries.length > 0 }">
                <div class="m-sign-role-head"><strong>{{ group.roleLabel }}</strong><span>{{ group.entries.length ? group.entries.length + ' 人已签' : '待签' }}</span></div>
                <div class="m-sign-strip" :class="{ empty: !group.entries.length }">
                  <div class="m-sign-entry" v-for="entry in group.entries" :key="entry.id">
                    <button type="button" class="m-sign-preview" :aria-label="'重签 ' + (entry.name || group.roleLabel + '第 ' + (entry.index + 1) + ' 位')" @click="openSig(entry)">
                      <img :src="entry.image" :alt="(entry.name || group.roleLabel) + '的签名'">
                      <span>{{ entry.name || '第 ' + (entry.index + 1) + ' 位' }}</span>
                    </button>
                    <button type="button" class="m-sign-remove" :aria-label="'移除 ' + (entry.name || group.roleLabel) + ' 的签名'" @click="removeSig(entry)"><m-icon name="x" :size="11"/></button>
                  </div>
                  <button type="button" class="m-sign-add" :aria-label="'为' + group.roleLabel + '添加签名'" @click="openSig(group.next)"><m-icon name="pen" :size="15"/>{{ group.entries.length ? '继续签字' : '点击签字' }}</button>
                </div>
              </div>
            </div>
          </section>

          <div class="m-end-tip"><m-icon name="info" :size="15"/><span>检查完成后，点击底部“完成 / 回传”选择局域网回传或离线导出 ZIP。</span></div>
        </template>
      </template>
    </main>

    <!-- 底部常驻完成栏（精简为单行紧凑条） -->
    <div class="m-bottom-bar compact" v-if="record && booted">
      <div class="m-bottom-status" :title="autoSaveLabel || dirtyLabel" role="status" aria-live="polite">
        <span class="m-dot" :class="{ ready: offlineReady }" aria-hidden="true"></span>
        <span class="m-bottom-label">{{ bottomSaveLabel }}</span>
      </div>
      <button type="button" class="m-btn primary m-finish-btn compact" @click="openFinish"><m-icon name="upload" :size="15"/>完成 / 回传</button>
    </div>

    <!-- 连接 PC 弹层 -->
    <div v-if="connectOpen" class="m-overlay" role="dialog" aria-modal="true" aria-label="连接 PC 获取任务" v-dialog="closeConnect">
      <div class="m-overlay-head">
        <button type="button" class="m-overlay-back" :disabled="connectBusy" @click="closeConnect">‹ 关闭</button>
        <h2>连接 PC 获取任务</h2><span class="m-overlay-spacer"></span>
      </div>
      <div class="m-overlay-body">
        <div class="m-card">
          <label class="m-label" for="mConnectInput">任务链接或记录编号</label>
          <input id="mConnectInput" class="m-input big" data-autofocus v-model="connectInput" placeholder="粘贴 https://192.168.x.x:8443/mobile/?task=GCJL-2026-001 或输入 GCJL-2026-001" @keyup.enter="fetchFromPC">
          <p class="m-hint">推荐直接用手机相机扫描 PC 二维码，会自动打开本页并拉取任务；也可粘贴链接，或仅输入记录编号从当前 PC 拉取。</p>
          <button class="m-btn primary big full" :disabled="connectBusy" @click="fetchFromPC">
            <m-icon :name="connectBusy ? 'refresh' : 'wifi'" :size="20" :class="{ spin: connectBusy }"/>{{ connectBusy ? '正在连接 PC…' : '连网获取任务' }}
          </button>
          <label class="m-btn secondary big full m-file-btn" :class="{ disabled: connectScanBusy || connectBusy }" role="button" tabindex="0" :aria-disabled="connectScanBusy || connectBusy ? 'true' : 'false'" aria-label="拍照或从相册选择二维码图片进行识别" @keydown.enter.self.prevent="$event.currentTarget.click()" @keydown.space.self.prevent="$event.currentTarget.click()">
            <input type="file" accept="image/*" capture="environment" hidden tabindex="-1" :disabled="connectScanBusy || connectBusy" @change="scanQrImage">
            <m-icon :name="connectScanBusy ? 'refresh' : 'camera'" :size="20" :class="{ spin: connectScanBusy }"/>{{ connectScanBusy ? '正在识别二维码…' : '拍照 / 相册识别二维码' }}
          </label>
          <div v-if="connectError" class="m-result err" role="alert"><m-icon name="alert" :size="17"/><span>{{ connectError }}</span></div>
        </div>
        <div class="m-card" v-if="tasks.length">
          <div class="m-section-head"><h2>本机已缓存任务</h2><span>{{ tasks.length }} 个</span></div>
          <button class="m-task-item" v-for="t in tasks" :key="t.record_id" @click="openCached(t.record_id)">
            <div class="m-task-item-main">
              <div class="m-task-item-top"><strong>{{ t.record_id }}</strong><span class="m-badge" :class="{ dirty: t.dirty }">{{ t.dirty ? '待回传' : (t.synced_at ? '已回传' : '本机缓存') }}</span></div>
              <p>{{ t.meta.document_title || t.meta.title_prefix || '工序 / 部门' }} · 得分 {{ t.meta.total_score }}/{{ t.meta.max_total_score }} · {{ fmtTime(t.updated_at) }} 更新</p>
            </div>
            <span class="m-chev">›</span>
          </button>
        </div>
        <div class="m-card m-hint-card">
          <h3><m-icon name="info" :size="17"/>如何扫码与离线使用？</h3>
          <ol>
            <li>确保手机与 PC 连同一 Wi-Fi，或连接笔记本开启的移动热点；</li>
            <li>用手机系统相机扫描 PC 弹窗中的二维码，浏览器会打开本页并自动拉取任务；</li>
            <li>首次打开自签名 HTTPS 时按 PC 弹窗提示信任证书（或安装本地 CA）；</li>
            <li>顶部状态变为“已离线就绪”后，开启飞行模式即可完整检查、拍照与签字。</li>
          </ol>
        </div>
      </div>
    </div>

    <!-- 完成检查与双通道回传 -->
    <div v-if="finishOpen && record" class="m-overlay m-finish-overlay" role="dialog" aria-modal="true" aria-label="完成检查与回传" v-dialog="closeFinish">
      <div class="m-overlay-head">
        <button type="button" class="m-overlay-back" :disabled="finishBusy" @click="closeFinish">‹ 返回</button>
        <h2>完成检查与回传</h2><span class="m-overlay-spacer"></span>
      </div>
      <div class="m-overlay-body">
        <div class="m-card m-finish-summary">
          <div class="m-finish-task">{{ record.meta.record_id }}</div>
          <h3>{{ taskTitle }}</h3>
          <div class="m-finish-stats">
            <div><b>{{ doneItems }}/{{ items.length }}</b><span>已检项</span></div>
            <div><b>{{ totalScore }}/{{ maxTotalScore }}</b><span>总得分</span></div>
            <div><b>{{ ncs.length }}</b><span>不符合项</span></div>
          </div>
          <p class="m-saved-line"><m-icon name="check" :size="16"/>{{ autoSaveLabel || '所有更改已自动保存在本机 IndexedDB' }}</p>
        </div>

        <div class="m-card m-channel">
          <div class="m-channel-head"><span class="m-ch-badge">通道 A</span><h3>局域网一键回传 PC</h3></div>
          <p>连回同一 Wi-Fi 或热点后，把记录与压缩照片打包回传到 PC。</p>
          <button class="m-btn primary big full" :disabled="finishBusy || !online" @click="uploadToPC">
            <m-icon :name="finishBusy ? 'refresh' : 'wifi'" :size="18" :class="{ spin: finishBusy }"/>{{ finishBusy ? '正在回传…' : '回传到 PC' }}
          </button>
          <p class="m-hint warn" v-if="!online"><m-icon name="wifiOff" :size="14"/>当前处于离线状态，请先关闭飞行模式并连接与 PC 相同的网络。</p>
        </div>

        <div class="m-card m-channel">
          <div class="m-channel-head"><span class="m-ch-badge alt">通道 B</span><h3>纯离线导出数据包</h3></div>
          <p>不依赖网络：把记录与压缩照片打包为 ZIP，传回 PC 后在「导入手机数据包」中载入。</p>
          <button class="m-btn secondary big full" :disabled="finishBusy" @click="downloadZip">
            <m-icon name="download" :size="18"/>导出 {{ record.meta.record_id }}_mobile.zip
          </button>
          <button v-if="shareSupported" class="m-btn ghost full m-share-btn" :disabled="finishBusy" @click="shareZip">
            <m-icon name="share" :size="17"/>分享 / 发送数据包
          </button>
        </div>

        <div v-if="finishMsg" class="m-result" :class="uploadOk ? 'ok' : 'err'" role="status" aria-live="polite">
          <m-icon :name="uploadOk ? 'check' : 'alert'" :size="17"/><span>{{ finishMsg }}</span>
        </div>
        <p class="m-hint center">回传成功后，可在 PC 主控台打开记录并导出 Word / PDF。</p>
      </div>
    </div>

    <!-- 全屏手写签名板 -->
    <div v-if="sigOpen" class="m-sig-overlay" role="dialog" aria-modal="true" :aria-label="sigRoleLabel + ' 手写签名'" v-dialog="closeSig">
      <div class="m-overlay-head">
        <button type="button" class="m-overlay-back" data-autofocus @click="closeSig">‹ 取消</button>
        <h2>{{ sigRoleLabel }} · 手写签名</h2><span class="m-overlay-spacer"></span>
      </div>
      <div class="m-sig-body">
        <p class="m-hint" id="mSigHint">请在下方白色区域用手指手写签名，确认后自动保存到本机。</p>
        <div class="m-sig-canvas-wrap">
          <canvas ref="sigCanvas" class="m-sig-canvas" role="img" :aria-label="sigRoleLabel + ' 手写签名区域，用手指绘制'" aria-describedby="mSigHint" @pointerdown="sigStart" @pointermove="sigMove" @pointerup="sigEnd" @pointercancel="sigEnd" @pointerleave="sigEnd"></canvas>
          <div class="m-sig-baseline" aria-hidden="true"><span>签名区域</span></div>
        </div>
        <div class="m-sig-actions">
          <button type="button" class="m-btn ghost big" @click="sigClear"><m-icon name="refresh" :size="19"/>重写</button>
          <button type="button" class="m-btn primary big" :disabled="!sigHasStroke && !sigInitial" @click="sigApply"><m-icon name="check" :size="20"/>确认保存</button>
        </div>
      </div>
    </div>

    <!-- 照片大图预览 -->
    <div v-if="previewPhoto" class="m-lightbox" role="dialog" aria-modal="true" aria-label="照片大图预览" v-dialog="closePreview" @click="closePreview">
      <button type="button" class="m-lightbox-close" aria-label="关闭照片预览" data-autofocus @click.stop="closePreview"><m-icon name="x" :size="22"/></button>
      <img :src="previewPhoto.url" :alt="previewPhoto.filename">
      <div class="m-lightbox-cap">{{ previewPhoto.filename }}</div>
    </div>

    <!-- Toast -->
    <div class="m-toasts" aria-live="polite">
      <div v-for="t in toasts" :key="t.id" class="m-toast" :class="'toast-' + t.type" role="status">
        <span>{{ t.message }}</span><button type="button" aria-label="关闭提示" @click="dismissToast(t.id)"><m-icon name="x" :size="14"/></button>
      </div>
    </div>
  </div>
  `;
})();
