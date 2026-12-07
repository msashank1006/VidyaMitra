import { ArrowRight } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

export const CHART_COLORS = {
  purple: '#8B5CF6',
  indigo: '#312E81',
  cyan: '#22D3EE',
  navy: '#101D35',
  emerald: '#0F766E',
  amber: '#EA580C',
  rose: '#DC2626',
  slate: '#52627A',
  track: '#DCE5F2',
};

export const CHART_PALETTE = [
  CHART_COLORS.purple,
  CHART_COLORS.indigo,
  CHART_COLORS.cyan,
  CHART_COLORS.emerald,
  CHART_COLORS.amber,
  CHART_COLORS.navy,
];

const TOOLTIP_STYLE = {
  backgroundColor: 'rgba(16, 29, 53, 0.96)',
  border: '1px solid rgba(34, 211, 238, 0.38)',
  borderRadius: '10px',
  fontSize: '0.82rem',
  color: '#F0F5FA',
  boxShadow: '0 10px 26px rgba(16, 29, 53, 0.28)',
};

const TOOLTIP_ITEM_STYLE = { color: '#F0F5FA', fontWeight: 500 };
const TOOLTIP_LABEL_STYLE = { color: '#22D3EE', fontWeight: 700, marginBottom: '2px' };

function useAnimateCharts() {
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    return !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }
  return false;
}

export function ChartCard({
  title,
  subtitle = '',
  badge = '',
  badgeTone = 'purple',
  empty = false,
  emptyMessage = 'No data available yet.',
  summaryText = '',
  children,
}) {
  return (
    <figure className="card chart-card" style={{ margin: 0 }}>
      <div className="chart-card-header">
        <div>
          <h2 className="card-title" style={{ marginBottom: subtitle ? '0.15rem' : 0 }}>
            {title}
          </h2>
          {subtitle && (
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', margin: 0 }}>
              {subtitle}
            </p>
          )}
        </div>
        {badge && (
          <span className={`badge ${badgeTone === 'info' ? 'badge-info' : 'badge-purple'}`}>
            {badge}
          </span>
        )}
      </div>

      {empty ? (
        <div className="chart-empty" role="status">
          {emptyMessage}
        </div>
      ) : (
        <div className="chart-body" role="img" aria-label={summaryText || title}>
          {children}
        </div>
      )}

      {summaryText && <figcaption className="chart-summary">{summaryText}</figcaption>}
    </figure>
  );
}

export function ScoreGaugeChart({
  title,
  subtitle = '',
  score,
  max = 100,
  unit = '%',
  color = CHART_COLORS.purple,
  emptyMessage = 'No score recorded yet.',
  summaryText = '',
  badge = '',
}) {
  const shouldAnimate = useAnimateCharts();
  const hasScore = score !== null && score !== undefined && Number.isFinite(Number(score));
  const clamped = hasScore ? Math.max(0, Math.min(Number(score), max)) : 0;
  const remaining = Math.max(max - clamped, 0);
  const data = [
    { name: 'Achieved', value: clamped },
    { name: 'Remaining', value: remaining },
  ];

  return (
    <ChartCard
      title={title}
      subtitle={subtitle}
      badge={badge}
      empty={!hasScore}
      emptyMessage={emptyMessage}
      summaryText={summaryText || (hasScore ? `${title}: ${clamped} out of ${max}${unit === '%' ? '%' : ''}.` : '')}
    >
      <div className="gauge-wrap">
        <ResponsiveContainer width="100%" height={190} minWidth={160} minHeight={160}>
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              cx="50%"
              cy="50%"
              startAngle={90}
              endAngle={-270}
              innerRadius={56}
              outerRadius={78}
              stroke="none"
              isAnimationActive={shouldAnimate}
              animationDuration={550}
              animationEasing="ease-out"
            >
              <Cell fill={color} />
              <Cell fill={CHART_COLORS.track} />
            </Pie>
            <Tooltip contentStyle={TOOLTIP_STYLE} itemStyle={TOOLTIP_ITEM_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} />
          </PieChart>
        </ResponsiveContainer>
        <div className="gauge-center" aria-hidden="true">
          <div className="gauge-value">
            {Math.round(clamped)}
            <span className="gauge-unit">{unit}</span>
          </div>
          <div className="gauge-sub">of {max}</div>
        </div>
      </div>
    </ChartCard>
  );
}

export function CategoryBarChart({
  title,
  subtitle = '',
  data = [],
  dataKey = 'value',
  secondaryKey = '',
  primaryLabel = 'Value',
  secondaryLabel = 'Required',
  layout = 'horizontal',
  xLabel = '',
  yLabel = '',
  maxDomain,
  height = 250,
  emptyMessage = 'No category data available yet.',
  summaryText = '',
  badge = '',
  badgeTone = 'purple',
}) {
  const shouldAnimate = useAnimateCharts();
  const isVerticalLayout = layout === 'vertical';
  const cleanData = Array.isArray(data) ? data : [];

  return (
    <ChartCard
      title={title}
      subtitle={subtitle}
      badge={badge}
      badgeTone={badgeTone}
      empty={cleanData.length === 0}
      emptyMessage={emptyMessage}
      summaryText={summaryText}
    >
      <ResponsiveContainer width="100%" height={height} minWidth={180} minHeight={180}>
        <BarChart
          data={cleanData}
          layout={isVerticalLayout ? 'vertical' : 'horizontal'}
          margin={{ top: 10, right: 16, left: isVerticalLayout ? 16 : 0, bottom: xLabel ? 18 : 6 }}
        >
          <CartesianGrid strokeDasharray="3 3" stroke="#DCE5F2" />
          {isVerticalLayout ? (
            <>
              <XAxis
                type="number"
                domain={maxDomain ? [0, maxDomain] : [0, 'auto']}
                tick={{ fontSize: 12, fill: '#334155' }}
              />
              <YAxis
                type="category"
                dataKey="label"
                width={130}
                tick={{ fontSize: 11, fill: '#101D35' }}
              />
            </>
          ) : (
            <>
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: '#101D35' }}
                label={xLabel ? { value: xLabel, position: 'insideBottom', offset: -10, fontSize: 11, fill: '#52627A' } : undefined}
              />
              <YAxis
                domain={maxDomain ? [0, maxDomain] : [0, 'auto']}
                tick={{ fontSize: 12, fill: '#334155' }}
                label={yLabel ? { value: yLabel, angle: -90, position: 'insideLeft', fontSize: 11, fill: '#52627A' } : undefined}
              />
            </>
          )}
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            itemStyle={TOOLTIP_ITEM_STYLE}
            labelStyle={TOOLTIP_LABEL_STYLE}
            cursor={{ fill: 'rgba(139, 92, 246, 0.08)' }}
          />
          {secondaryKey && <Legend wrapperStyle={{ fontSize: '0.8rem' }} />}
          <Bar
            dataKey={dataKey}
            name={primaryLabel}
            fill={CHART_COLORS.purple}
            radius={isVerticalLayout ? [0, 6, 6, 0] : [6, 6, 0, 0]}
            isAnimationActive={shouldAnimate}
            animationDuration={550}
            animationEasing="ease-out"
          >
            {cleanData.map((entry, idx) => (
              <Cell key={`bar-cell-${idx}`} fill={entry.color || CHART_COLORS.purple} />
            ))}
          </Bar>
          {secondaryKey && (
            <Bar
              dataKey={secondaryKey}
              name={secondaryLabel}
              fill={CHART_COLORS.navy}
              radius={isVerticalLayout ? [0, 6, 6, 0] : [6, 6, 0, 0]}
              isAnimationActive={shouldAnimate}
              animationDuration={550}
              animationEasing="ease-out"
            />
          )}
        </BarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function TrendLineChart({
  title,
  subtitle = '',
  data = [],
  dataKey = 'score',
  xKey = 'label',
  seriesLabel = 'Score',
  xLabel = '',
  yLabel = 'Score',
  maxDomain = 100,
  height = 240,
  emptyMessage = 'No history recorded yet.',
  summaryText = '',
  badge = '',
  badgeTone = 'purple',
}) {
  const shouldAnimate = useAnimateCharts();
  const cleanData = Array.isArray(data) ? data : [];

  return (
    <ChartCard
      title={title}
      subtitle={subtitle}
      badge={badge}
      badgeTone={badgeTone}
      empty={cleanData.length === 0}
      emptyMessage={emptyMessage}
      summaryText={summaryText}
    >
      <ResponsiveContainer width="100%" height={height} minWidth={180} minHeight={180}>
        <LineChart data={cleanData} margin={{ top: 10, right: 16, left: 0, bottom: xLabel ? 18 : 6 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#DCE5F2" />
          <XAxis
            dataKey={xKey}
            tick={{ fontSize: 11, fill: '#101D35' }}
            label={xLabel ? { value: xLabel, position: 'insideBottom', offset: -10, fontSize: 11, fill: '#52627A' } : undefined}
          />
          <YAxis
            domain={maxDomain ? [0, maxDomain] : [0, 'auto']}
            tick={{ fontSize: 12, fill: '#334155' }}
            label={yLabel ? { value: yLabel, angle: -90, position: 'insideLeft', fontSize: 11, fill: '#52627A' } : undefined}
          />
          <Tooltip contentStyle={TOOLTIP_STYLE} itemStyle={TOOLTIP_ITEM_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} />
          <Legend wrapperStyle={{ fontSize: '0.8rem' }} />
          <Line
            type="monotone"
            dataKey={dataKey}
            name={seriesLabel}
            stroke={CHART_COLORS.purple}
            strokeWidth={2.75}
            dot={{ r: 4, fill: CHART_COLORS.indigo, stroke: '#ffffff', strokeWidth: 1.5 }}
            activeDot={{ r: 7, fill: CHART_COLORS.cyan, stroke: CHART_COLORS.navy, strokeWidth: 2 }}
            isAnimationActive={shouldAnimate}
            animationDuration={550}
            animationEasing="ease-out"
          />
        </LineChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function DistributionDonutChart({
  title,
  subtitle = '',
  data = [],
  height = 230,
  emptyMessage = 'No items to display yet.',
  summaryText = '',
  badge = '',
  badgeTone = 'purple',
}) {
  const shouldAnimate = useAnimateCharts();
  const cleanData = Array.isArray(data) ? data.filter((d) => Number(d.value) > 0) : [];

  return (
    <ChartCard
      title={title}
      subtitle={subtitle}
      badge={badge}
      badgeTone={badgeTone}
      empty={cleanData.length === 0}
      emptyMessage={emptyMessage}
      summaryText={summaryText}
    >
      <ResponsiveContainer width="100%" height={height} minWidth={180} minHeight={180}>
        <PieChart>
          <Pie
            data={cleanData}
            dataKey="value"
            nameKey="label"
            cx="50%"
            cy="50%"
            innerRadius={48}
            outerRadius={78}
            paddingAngle={2}
            isAnimationActive={shouldAnimate}
            animationDuration={550}
            animationEasing="ease-out"
          >
            {cleanData.map((entry, idx) => (
              <Cell key={`pie-cell-${idx}`} fill={entry.color || CHART_PALETTE[idx % CHART_PALETTE.length]} />
            ))}
          </Pie>
          <Tooltip contentStyle={TOOLTIP_STYLE} itemStyle={TOOLTIP_ITEM_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} />
          <Legend wrapperStyle={{ fontSize: '0.8rem' }} />
        </PieChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function RadarPerformanceChart({
  title,
  subtitle = '',
  data = [],
  height = 260,
  emptyMessage = 'No category scores available yet.',
  summaryText = '',
  badge = '',
}) {
  const shouldAnimate = useAnimateCharts();
  const cleanData = Array.isArray(data) ? data : [];

  return (
    <ChartCard
      title={title}
      subtitle={subtitle}
      badge={badge}
      empty={cleanData.length === 0}
      emptyMessage={emptyMessage}
      summaryText={summaryText}
    >
      <ResponsiveContainer width="100%" height={height} minWidth={180} minHeight={180}>
        <RadarChart data={cleanData} cx="50%" cy="50%" outerRadius="72%">
          <PolarGrid stroke="#CBD9EA" />
          <PolarAngleAxis dataKey="label" tick={{ fontSize: 11, fill: '#101D35' }} />
          <PolarRadiusAxis domain={[0, 100]} tick={{ fontSize: 10, fill: '#52627A' }} />
          <Radar
            name="Score"
            dataKey="value"
            stroke={CHART_COLORS.purple}
            fill={CHART_COLORS.purple}
            fillOpacity={0.28}
            isAnimationActive={shouldAnimate}
            animationDuration={550}
          />
          <Tooltip contentStyle={TOOLTIP_STYLE} itemStyle={TOOLTIP_ITEM_STYLE} labelStyle={TOOLTIP_LABEL_STYLE} />
        </RadarChart>
      </ResponsiveContainer>
    </ChartCard>
  );
}

export function FlowchartSteps({ title = 'Workflow', steps = [] }) {
  if (!steps.length) return null;
  return (
    <div className="flowchart-box" role="region" aria-label={title}>
      {title && <div className="flowchart-title">{title}</div>}
      <div className="flowchart-steps">
        {steps.map((step, idx) => (
          <div key={`fc-step-${idx}`} className="flowchart-item">
            <div className="flowchart-node">{step}</div>
            {idx < steps.length - 1 && (
              <ArrowRight size={16} className="flowchart-arrow" aria-hidden="true" />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
