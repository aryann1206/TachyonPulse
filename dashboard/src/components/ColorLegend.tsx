interface ColorLegendProps {
  colorBy: 'module' | 'package' | 'self';
}

const MODULE_COLORS: Record<string, string> = {
  stdlib: '#4a90d9',
  app: '#e67e22',
  native: '#27ae60',
  unknown: '#95a5a6',
};

const MODULE_LABELS: Record<string, string> = {
  stdlib: 'Standard Library',
  app: 'Application Code',
  native: 'Native/C Extensions',
  unknown: 'Unknown/Other',
};

export function ColorLegend({ colorBy }: ColorLegendProps) {
  if (colorBy === 'self') {
    return (
      <div className="color-legend" role="region" aria-label="Self time color scale">
        <h3>Self Time</h3>
        <div className="legend-gradient">
          <span>Low</span>
          <div className="gradient-bar" />
          <span>High</span>
        </div>
        <p className="legend-note">Viridis color scale representing self sample count</p>
      </div>
    );
  }

  if (colorBy === 'package') {
    return (
      <div className="color-legend" role="region" aria-label="Package color legend">
        <h3>Packages</h3>
        <p className="legend-note">Colors assigned by package name hash</p>
      </div>
    );
  }

  return (
    <div className="color-legend" role="region" aria-label="Module type color legend">
      <h3>Module Types</h3>
      <ul className="legend-list">
        {(Object.entries(MODULE_COLORS) as [string, string][]).map(([type, color]) => (
          <li key={type} className="legend-item">
            <span
              className="legend-color"
              style={{ backgroundColor: color }}
              aria-hidden="true"
            />
            <span className="legend-label">{MODULE_LABELS[type] || type}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}