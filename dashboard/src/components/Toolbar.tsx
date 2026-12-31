import { Theme } from '../types';

interface ToolbarProps {
  theme: Theme;
  onToggleTheme: () => void;
  searchQuery: string;
  onSearch: (query: string) => void;
  colorBy: 'module' | 'package' | 'self';
  onColorByChange: (value: 'module' | 'package' | 'self') => void;
  hasData: boolean;
}

export function Toolbar({
  theme,
  onToggleTheme,
  searchQuery,
  onSearch,
  colorBy,
  onColorByChange,
  hasData,
}: ToolbarProps) {
  return (
    <header className="toolbar" role="banner">
      <div className="toolbar-left">
        <h1 className="logo">TachyonPulse</h1>
        <span className="divider" aria-hidden="true">|</span>
        <label htmlFor="search" className="sr-only">Search frames</label>
        <input
          id="search"
          type="search"
          className="search-input"
          placeholder="Search frames..."
          value={searchQuery}
          onChange={(e) => onSearch(e.target.value)}
          disabled={!hasData}
          aria-label="Search frames"
        />
      </div>
      <div className="toolbar-center">
        <label htmlFor="color-by" className="sr-only">Color by</label>
        <select
          id="color-by"
          className="select"
          value={colorBy}
          onChange={(e) => onColorByChange(e.target.value as 'module' | 'package' | 'self')}
          disabled={!hasData}
          aria-label="Color by"
        >
          <option value="module">Color by Module</option>
          <option value="package">Color by Package</option>
          <option value="self">Color by Self Time</option>
        </select>
      </div>
      <div className="toolbar-right">
        <button
          className="btn btn-icon"
          onClick={onToggleTheme}
          aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
          title={`Switch to ${theme === 'light' ? 'dark' : 'light'} mode`}
        >
          {theme === 'light' ? (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
            </svg>
          ) : (
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <circle cx="12" cy="12" r="5" />
              <line x1="12" y1="1" x2="12" y2="3" />
              <line x1="12" y1="21" x2="12" y2="23" />
              <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
              <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
              <line x1="1" y1="12" x2="3" y2="12" />
              <line x1="21" y1="12" x2="23" y2="12" />
              <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
              <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
            </svg>
          )}
        </button>
      </div>
    </header>
  );
}