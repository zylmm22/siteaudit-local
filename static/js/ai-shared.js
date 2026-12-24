/* 第 3 阶段：本地离线 AI 前端公共工具（模式定义、推荐算法镜像、照片收集、备注告警解析）
   说明：recommendAiMode 的关键词表与 services/ai_service.py::MODE_KEYWORDS 保持一致；
   后端仍支持 mode="auto" 自行推荐，前端镜像仅用于按钮高亮与批量进度文案。 */
(function () {
  const SA = (window.SiteAudit = window.SiteAudit || {});

  const AI_MODES = [
    {
      key: 'ocr_verify',
      label: '读证件/测效期',
      busy: '核验中…',
      icon: 'file-check',
      field: 'ai_ocr_note',
      short: '证件核验',
      title: 'OCR 提取证件 / 计量标签 / 温湿度仪表文字，自动比对有效期与检查日期',
    },
    {
      key: 'vision_defect',
      label: 'AI 看图写隐患',
      busy: '分析中…',
      icon: 'eye',
      field: 'ai_vision_note',
      short: '视觉隐患',
      title: '调用本机 Ollama 视觉模型，对照检查标准生成 1~2 句规范隐患描述',
    },
    {
      key: 'record_transcribe',
      label: '纸质记录转文字',
      busy: '转录中…',
      icon: 'clipboard',
      field: 'ai_ocr_note',
      short: '记录转录',
      title: 'RapidOCR 快速转录纸质 / 手写记录；开启“深度识别”后改用视觉大模型整理为键值对',
    },
  ];
  const MODE_MAP = {};
  AI_MODES.forEach((m) => { MODE_MAP[m.key] = m; });
  SA.AI_MODES = AI_MODES;
  SA.AI_MODE_MAP = MODE_MAP;
  SA.aiModeLabel = function (key) { return MODE_MAP[key] ? MODE_MAP[key].label : (key || ''); };
  SA.aiModeShort = function (key) { return MODE_MAP[key] ? MODE_MAP[key].short : (key || ''); };

  /** 从 OCR 备注中识别效期告警级别：expired（红）/ near（黄）/ ''（无） */
  SA.aiNoteLevel = function (note) {
    const text = String(note || '');
    if (text.indexOf('【AI 核验预警') >= 0) return 'expired';
    if (text.indexOf('【临期提醒') >= 0) return 'near';
    return '';
  };

  /** 把备注拆成行并标注高亮级别，供只读参考区逐行渲染 */
  SA.aiNoteLines = function (note) {
    return String(note || '').split(/\r?\n/).map((line) => {
      let level = '';
      if (line.indexOf('【AI 核验预警') >= 0) level = 'expired';
      else if (line.indexOf('【临期提醒') >= 0) level = 'near';
      else if (line.indexOf('【效期核验通过') >= 0) level = 'ok';
      else if (line.indexOf('【未识别到') >= 0) level = 'warn';
      return { text: line, level };
    });
  };

  SA.aiPhotoKey = function (targetType, ownerKey, photoId, mode) {
    return [targetType, ownerKey, photoId, mode].join('::');
  };

  // 与 services/ai_service.py::MODE_KEYWORDS 保持一致
  const MODE_KEYWORDS = {
    record_transcribe: ['手写', '纸质', '记录表', '记录单', '记录本', '记录', '台账', '点检表', '交接记录', '交接班', '工作令', '检验记录', '自检记录', '专检记录', '自检', '专检', '巡检记录', '原始记录', '填写', '签字确认', '签名', '表单', '笔录', '温湿度记录'],
    ocr_verify: ['上岗证', '资格证', '资质证', '证件', '证书', '有效期', '计量', '校准', '检定', '合格证', '标签', '批号', '保质期', '生产日期', '温湿度计', '温度计', '湿度计', '温湿度', '仪表', '读数', '示值', '工艺限值', '限值', '参数', '原材料', '物料标识', '限用日期', '压力表', '电子秤', '卡尺', '千分尺'],
    vision_defect: ['6s', '整理', '整顿', '清扫', '清洁', '素养', '安全', '散落', '码放', '摆放', '定置', '混批', '混料', '混放', '混阻', '防护', '穿戴', '劳保', '工装', '台面', '工位', '现场环境', '标识', '不合格品', '隔离', '堆放', '通道', '杂物', '油污', '跑冒滴漏', '隐患', '卫生', '状态标识', '区域', '整洁', '干净', '角落', '夹缝'],
  };

  SA.recommendAiMode = function (rawText) {
    const text = String(rawText || '').toLowerCase();
    const scores = {};
    Object.keys(MODE_KEYWORDS).forEach((mode) => {
      let total = 0;
      MODE_KEYWORDS[mode].forEach((kw) => {
        const k = kw.toLowerCase();
        let count = 0;
        let idx = text.indexOf(k);
        while (idx >= 0) { count += 1; idx = text.indexOf(k, idx + k.length); }
        if (count) total += k.length * Math.min(count, 3);
      });
      scores[mode] = total;
    });
    let best = 'vision_defect';
    let bestScore = 0;
    ['ocr_verify', 'record_transcribe', 'vision_defect'].forEach((mode) => {
      if (scores[mode] > bestScore) { best = mode; bestScore = scores[mode]; }
    });
    return best;
  };

  function itemStandard(item) {
    if (!item) return '';
    if (item.raw_text) return String(item.raw_text);
    return (item.sub_items || []).map((s) => s.text || '').join('\n');
  }

  /** 收集检查记录中所有可识图的现场照片（检查项照片 + NC 整改前照片），附带推荐模式 */
  SA.aiCollectPhotos = function (record) {
    const list = [];
    if (!record) return list;
    (record.checklist_items || []).forEach((item) => {
      const mode = SA.recommendAiMode(itemStandard(item));
      (item.photos || []).forEach((photo) => {
        list.push({
          key: `item:${item.item_no}:${photo.id}`,
          targetType: 'item',
          ownerKey: item.item_no,
          itemNo: item.item_no,
          ncId: '',
          subId: '',
          photo,
          photoId: photo.id,
          filename: photo.filename || photo.id,
          label: `检查项 ${item.item_no}`,
          mode,
        });
      });
    });
    (record.nc_records || []).forEach((nc) => {
      const item = (record.checklist_items || []).find((it) => it.item_no === nc.linked_item_no);
      const mode = SA.recommendAiMode(item ? itemStandard(item) : (nc.description || ''));
      (nc.photos_before || []).forEach((photo) => {
        list.push({
          key: `nc:${nc.nc_id}:${photo.id}`,
          targetType: 'nc',
          ownerKey: nc.nc_id,
          itemNo: null,
          ncId: nc.nc_id,
          subId: nc.linked_sub_id || '',
          photo,
          photoId: photo.id,
          filename: photo.filename || photo.id,
          label: nc.nc_id,
          mode,
        });
      });
    });
    return list;
  };

  /** 尚未运行过任何 AI 识别的照片（用于“一键批量识别全部待分析照片”） */
  SA.aiPendingPhotos = function (record) {
    return SA.aiCollectPhotos(record).filter((d) => !(d.photo && Array.isArray(d.photo.ai_modes) && d.photo.ai_modes.length));
  };

  /** 采纳文本：覆盖或追加（追加时自动去重，保留人工原文） */
  SA.aiAdoptText = function (existing, addition, kind) {
    const cur = String(existing || '').trim();
    const add = String(addition || '').trim();
    if (!add) return cur;
    if (kind === 'append') {
      if (!cur) return add;
      if (cur.indexOf(add) >= 0) return cur;
      return cur + '\n' + add;
    }
    return add;
  };
})();
