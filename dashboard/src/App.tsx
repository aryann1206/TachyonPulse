import { useState, useCallback } from 'react';
import { Toolbar } from './components/Toolbar';
import { Sidebar } from './components/Sidebar';
import { FlamegraphView } from './components/FlamegraphView';
import { ColorLegend } from './components/ColorLegend';
import { Tooltip } from './components/Tooltip';
import { FlamegraphData, FrameNode } from './types';
import { parseFoldedData } from './utils/parseFolded';
import { useTheme } from './hooks/useTheme';

function App() {
  const { theme, toggleTheme } = useTheme();
  const [data, setData] = useState<FlamegraphData | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedNode, setSelectedNode] = useState<FrameNode | null>(null);
  const [tooltipPosition, setTooltipPosition] = useState<{ x: number; y: number } | null>(null);
  const [colorBy, setColorBy] = useState<'module' | 'package' | 'self'>('module');

  const handleFileLoad = useCallback((file: File) => {
    const reader = new FileReader();
    reader.onload = (e) => {
      const content = e.target?.result as string;
      const parsed = parseFoldedData(content);
      setData(parsed);
    };
    reader.readAsText(file);
  }, []);

  const handleDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
  }, []);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    const file = e.dataTransfer.files[0];
    if (file && (file.name.endsWith('.folded') || file.name.endsWith('.txt'))) {
      handleFileLoad(file);
    }
  }, [handleFileLoad]);

  const handleSearch = useCallback((query: string) => {
    setSearchQuery(query);
  }, []);

  const handleNodeClick = useCallback((node: FrameNode, event: React.MouseEvent) => {
    setSelectedNode(node);
    setTooltipPosition({ x: event.clientX, y: event.clientY });
  }, []);

  const handleMouseMove = useCallback((event: React.MouseEvent) => {
    if (selectedNode) {
      setTooltipPosition({ x: event.clientX, y: event.clientY });
    }
  }, [selectedNode]);

  const handleMouseLeave = useCallback(() => {
    setSelectedNode(null);
    setTooltipPosition(null);
  }, []);

  return (
    <div
      className={`app ${theme}`}
      onDragOver={handleDragOver}
      onDrop={handleDrop}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
    >
      <Toolbar
        theme={theme}
        onToggleTheme={toggleTheme}
        searchQuery={searchQuery}
        onSearch={handleSearch}
        colorBy={colorBy}
        onColorByChange={setColorBy}
        hasData={!!data}
      />
      <div className="app-main">
        <Sidebar
          data={data}
          searchQuery={searchQuery}
          onNodeClick={handleNodeClick}
        />
        <main className="flamegraph-container">
          {data ? (
            <FlamegraphView
              data={data}
              searchQuery={searchQuery}
              colorBy={colorBy}
              onNodeClick={handleNodeClick}
              onNodeHover={(node, pos) => {
                setSelectedNode(node);
                setTooltipPosition(pos);
              }}
              onNodeLeave={() => {
                setSelectedNode(null);
                setTooltipPosition(null);
              }}
            />
          ) : (
            <div className="drop-zone">
              <p>Drag and drop a <code>.folded</code> file here</p>
              <p>or click to select a file</p>
              <input
                type="file"
                accept=".folded,.txt"
                onChange={(e) => e.target.files?.[0] && handleFileLoad(e.target.files[0])}
                style={{ display: 'none' }}
                id="file-input"
              />
              <label htmlFor="file_input" className="btn btn-primary">
                Select File
              </label>
            </div>
          )}
        </main>
        <ColorLegend colorBy={colorBy} />
      </div>
      {selectedNode && tooltipPosition && (
        <Tooltip
          node={selectedNode}
          position={tooltipPosition}
        />
      )}
    </div>
  );
}

export default App;