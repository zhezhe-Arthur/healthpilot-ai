import { CalendarOutlined, SafetyOutlined } from '@ant-design/icons';
import { sections, type PlanPreview } from '../utils/planPreview';

function mentionsQuantity(text: string, quantity: number, unit: string) {
  const compact = text.replace(/\s/g, '');
  const target = String(quantity) + unit.replace(/\s/g, '');
  const index = compact.indexOf(target);
  return index >= 0 && (index === 0 || !/[\d.]/.test(compact[index - 1] ?? ''));
}

export function PlanPreviewCard({
  plan,
  label = '候选计划 · 待确认',
  preview = true,
}: {
  plan: PlanPreview;
  label?: string;
  preview?: boolean;
}) {
  // 服务端已经按画像时区确定日期。按日历日加算，不转换为浏览器本地时间。
  const start = Date.parse(plan.weekStartDate + 'T00:00:00Z');
  const dates = Array.from('一二三四五六日', (label, index) => ({
    weekday: '周' + label,
    date: new Date(start + index * 86400000).toISOString().slice(0, 10),
  }));
  return (
    <section
      className="plan-preview"
      aria-label={preview ? '候选健康计划' : label}
    >
      <div className="preview-heading">
        <h2>
          <CalendarOutlined /> 七天健康计划
        </h2>
        <span>{label}</span>
      </div>
      <div className="preview-range">
        {plan.weekStartDate} 至 {dates.at(-1)?.date}
      </div>
      {Object.entries(sections).map(([key, label]) => {
        const items = plan.items.filter((item) => item.category === key);
        if (!items.length) return null;
        return (
          <section key={key} className={'preview-section preview-' + key}>
            <h3>{label}</h3>
            {items.map((item) => (
              <div className="preview-task" key={item.sortOrder}>
                <div className="preview-line">
                  <strong>{item.title}</strong>
                  {!mentionsQuantity(
                    item.title,
                    item.targetQuantity,
                    item.targetUnit,
                  ) && (
                    <span>
                      {item.targetQuantity} {item.targetUnit}
                    </span>
                  )}
                </div>
                {item.description &&
                  item.description.trim() !== item.title.trim() && (
                    <p className="preview-description">{item.description}</p>
                  )}
                <div className="preview-days">
                  {dates.map(
                    ({ date, weekday }, index) =>
                      item.scheduledWeekdays.includes(String(index + 1)) && (
                        <time key={date} dateTime={date}>
                          {weekday} {date.slice(5).replace('-', '/')}
                        </time>
                      ),
                  )}
                </div>
              </div>
            ))}
          </section>
        );
      })}
      {preview && (
        <p className="preview-note">
          <SafetyOutlined />{' '}
          仅供参考，尚未保存或生效。请结合自身情况核对安排，不要据此调整用药。
        </p>
      )}
    </section>
  );
}
