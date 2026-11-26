        import {workspace} from '../workspace.js';
        import {request} from '../api.js';
        import {display, el} from '../dom.js';
        import {evidence} from '../store.js';
        import {dataView, status} from '../widgets.js';

        const page = {
  "title": "Theil–Sen 载重建议与复核",
  "module": "稳健载重建议",
  "caption": "稳健载重建议",
  "detail": "按路线和架型保留验证组，对台架突刺稳健估计载重趋势，签认后给派车应用。",
  "path": "/load_advisories",
  "columns": [
    {
      "name": "code",
      "label": "编号"
    },
    {
      "name": "truck",
      "label": "参照车架"
    },
    {
      "name": "route",
      "label": "场内路线"
    },
    {
      "name": "cycle",
      "label": "适用班次"
    },
    {
      "name": "rms_goal",
      "label": "合作社试车指标"
    },
    {
      "name": "ceiling_kg",
      "label": "建议装载上限 kg"
    },
    {
      "name": "slope",
      "label": "Theil–Sen 载重斜率"
    },
    {
      "name": "validation_mae",
      "label": "末段验证 MAE"
    },
    {
      "name": "exclusion_count",
      "label": "异动残差数"
    },
    {
      "name": "evidence_span",
      "label": "训练重量区间 kg"
    },
    {
      "name": "token",
      "label": "计算凭证"
    }
  ],
  "layout": "flip",
  "view": "table",
  "actions": [
    {
      "name": "fit_load",
      "label": "计算稳健载重建议",
      "path": "/load_advisories/fit-load",
      "fields": [
        {
          "name": "truck",
          "label": "参照车架",
          "kind": "text",
          "initial": "TRUCK-23"
        },
        {
          "name": "route",
          "label": "场内路线",
          "kind": "text",
          "initial": "EAST-REEF"
        },
        {
          "name": "cycle",
          "label": "适用班次",
          "kind": "text",
          "initial": "PM-02"
        },
        {
          "name": "rms_goal",
          "label": "试车指标",
          "kind": "float",
          "initial": 0.92
        }
      ],
      "help": "同一路线和架型按载重分层留出，试车上限约束建议范围。",
      "roles": [
        "operator",
        "reviewer"
      ],
      "success": "已写入"
    },
    {
      "name": "retry_fit",
      "label": "重试中断试算（沿用原试算单）",
      "path": "/load_advisories/retry-fit",
      "fields": [
        {
          "name": "token",
          "label": "原试算单号 / 计算凭证",
          "kind": "token",
          "initial": ""
        }
      ],
      "help": "不新增试算单；即使计算状态记录已过期，也按单内冻结的读数和训练、验证分组重新排队。",
      "roles": [
        "operator",
        "reviewer"
      ],
      "success": "已重新排队"
    },
    {
      "name": "confirm_load",
      "label": "签认载重建议",
      "path": "/load_advisories/confirm-load",
      "fields": [
        {
          "name": "code",
          "label": "签认建议号",
          "kind": "text",
          "initial": "AD-QA"
        },
        {
          "name": "token",
          "label": "计算凭证",
          "kind": "token",
          "initial": ""
        }
      ],
      "help": "签认将模型范围、误差与当班用途固化。",
      "roles": [
        "reviewer"
      ],
      "success": "已写入"
    }
  ]
};

        export const {title} = page;
        export const key = "load_advisories";

        function detailPanel() {
          const notice = status('输入试算单号或已签认建议号，查询当时冻结的读数和分组。');
          const output = el('div', {class: 'fit-detail-output'});
          const tokenInput = el('input', {name: 'token', type: 'text', value: evidence.get(), placeholder: '计算凭证 token'});
          const codeInput = el('input', {name: 'code', type: 'text', placeholder: '例如 AD-QA'});
          const button = el('button', {type: 'submit'}, '查询试算单明细');
          const form = el('form', {class: 'action', id: 'fit_detail_form'},
            el('h3', {}, '按试算单查明细'),
            el('p', {}, '这里显示试算申请时使用的读数，以及排序后每四条留出一条所确定的训练组、验证组；后来的补录和更正不会改写原单。'),
            el('div', {class: 'fields'},
              el('label', {}, el('span', {}, '明细试算单号 / token'), tokenInput),
              el('label', {}, el('span', {}, '或已签认建议号'), codeInput)),
            button, notice);

          form.addEventListener('submit', async event => {
            event.preventDefault();
            button.disabled = true;
            notice.className = 'status';
            output.replaceChildren();
            try {
              const token = tokenInput.value.trim();
              const code = codeInput.value.trim();
              const query = token ? 'token=' + encodeURIComponent(token) : 'code=' + encodeURIComponent(code);
              const detail = await request('/load_advisories/fit-detail?' + query);
              const columns = [
                {name: 'code', label: '观察编号'},
                {name: 'sensor_ref', label: '仪器记录号'},
                {name: 'load_kg', label: '当时载重 kg'},
                {name: 'rms', label: '当时 RMS'},
                {name: 'group_label', label: '当时分组'}
              ];
              const result = detail.result || detail.metrics || {};
              notice.textContent = '试算单 ' + display(detail.token) + ' · 状态 ' + display(detail.status)
                + ' · 训练 ' + (detail.groups?.training?.length ?? result.training ?? '—')
                + ' 条 / 验证 ' + (detail.groups?.validation?.length ?? result.held_out ?? '—') + ' 条';
              notice.classList.add('ok');
              output.replaceChildren(
                el('p', {class: 'detail-metrics'}, display(result)),
                dataView(detail.readings || detail.records || [], columns, 'table'));
            } catch (error) {
              notice.textContent = error.message;
              notice.classList.add('error');
            } finally {
              button.disabled = false;
            }
          });

          const panel = el('section', {class: 'actions fit-detail-panel', 'aria-label': '试算单明细'}, form, output);
          panel.loadDetail = ({token = '', code = ''} = {}) => {
            tokenInput.value = token;
            codeInput.value = code;
            form.requestSubmit();
            panel.scrollIntoView({block: 'nearest'});
          };
          return panel;
        }

        async function addRowDetailButtons(root, panel) {
          try {
            const rows = await request(page.path);
            const table = root.querySelector('.ledger table');
            if (!table) return;
            const header = table.querySelector('thead tr');
            header?.append(el('th', {scope: 'col'}, '明细'));
            table.querySelectorAll('tbody tr').forEach((tr, index) => {
              const row = rows[index];
              if (!row) return;
              const button = el('button', {
                type: 'button',
                class: 'quiet row-detail',
                onclick: () => panel.loadDetail({token: row.token, code: row.code})
              }, '明细');
              tr.append(el('td', {}, button));
            });
          } catch {
            // The query form remains available if list enhancement is unavailable.
          }
        }

        export async function render(root, role) {
          await workspace(root, role, page);
          const panel = detailPanel();
          root.append(panel);
          await addRowDetailButtons(root, panel);
        }
