import { FrameNode } from '../types';

interface TooltipProps {
  node: FrameNode;
  position: { x: number; y: number };
}

export function Tooltip({ node, position }: TooltipProps) {
  const selfPercentage = node.value > 0 ? ((node.selfValue / node.value) * 100).toFixed(1) : '0';

  return (
    <div
      className="tooltip"
      style={{
        left: position.x + 10,
        top: position.y - 10,
      }}
      role="tooltip"
    >
      <div className="tooltip-header">
        <span className="tooltip-name">{node.name}</span>
        <span className={`tooltip-module-type ${node.moduleType}`}>{node.moduleType}</span>
      </div>
      <div className="tooltip-stats">
        <div className="stat">
          <span className="stat-label">Total Samples</span>
          <span className="stat-value">{node.value.toLocaleString()}</span>
        </div>
        <div className="stat">
          <span className="stat-label">Self Samples</span>
          <span className="stat-value">{node.selfValue.toLocaleString()}</span>
        </div>
        <div className="stat">
          <span className="stat-label">Self %</span>
          <span className="stat-value">{selfPercentage}%</span>
        </div>
        {node.packageName && (
          <div className="stat">
            <span className="stat-label">Package</span>
            <span className="stat-value">{node.packageName}</span>
          </div>
        )}
        <div className="stat">
          <span className="stat-label">Depth</span>
          <span className="stat-value">{node.depth}</span>
        </div>
      </div>
    </div>
  );
}