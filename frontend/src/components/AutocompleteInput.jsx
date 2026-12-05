import { useMemo, useState } from 'react';

export default function AutocompleteInput({
  id,
  name,
  value,
  onChange,
  onSelectValue,
  suggestions = [],
  placeholder = '',
  className = 'form-input',
  style,
  required = false,
  maxSuggestions = 6,
  'aria-label': ariaLabel,
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const matches = useMemo(() => {
    const query = String(value || '').trim().toLowerCase();
    if (!query) return [];
    return suggestions
      .filter((item) => item.toLowerCase().startsWith(query) && item.toLowerCase() !== query)
      .slice(0, maxSuggestions);
  }, [value, suggestions, maxSuggestions]);

  const showDropdown = isOpen && matches.length > 0;

  const commitSelection = (selected) => {
    if (onSelectValue) {
      onSelectValue(selected);
    } else if (onChange) {
      onChange({ target: { name, value: selected } });
    }
    setIsOpen(false);
    setActiveIndex(-1);
  };

  const handleKeyDown = (e) => {
    if (!showDropdown) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % matches.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? matches.length - 1 : prev - 1));
    } else if (e.key === 'Enter' && activeIndex >= 0 && activeIndex < matches.length) {
      e.preventDefault();
      commitSelection(matches[activeIndex]);
    } else if (e.key === 'Escape') {
      setIsOpen(false);
      setActiveIndex(-1);
    }
  };

  const listboxId = id ? `${id}-listbox` : undefined;

  return (
    <div style={{ position: 'relative', ...style }}>
      <input
        id={id}
        name={name}
        type="text"
        className={className}
        placeholder={placeholder}
        value={value}
        required={required}
        aria-label={ariaLabel}
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={showDropdown}
        aria-controls={listboxId}
        aria-activedescendant={
          showDropdown && activeIndex >= 0 && id ? `${id}-opt-${activeIndex}` : undefined
        }
        onFocus={() => setIsOpen(true)}
        onBlur={() => {
          setIsOpen(false);
          setActiveIndex(-1);
        }}
        onChange={(e) => {
          setIsOpen(true);
          setActiveIndex(-1);
          onChange?.(e);
        }}
        onKeyDown={handleKeyDown}
        autoComplete="off"
      />

      {showDropdown && (
        <ul
          id={listboxId}
          role="listbox"
          style={{
            position: 'absolute',
            top: 'calc(100% + 4px)',
            left: 0,
            right: 0,
            zIndex: 30,
            margin: 0,
            padding: '0.25rem',
            listStyle: 'none',
            background: 'var(--bg-card)',
            border: '1px solid var(--border-color)',
            borderRadius: 'var(--radius-sm)',
            boxShadow: 'var(--shadow-md)',
            maxHeight: '220px',
            overflowY: 'auto',
          }}
        >
          {matches.map((item, idx) => {
            const isActive = idx === activeIndex;
            return (
              <li
                key={item}
                id={id ? `${id}-opt-${idx}` : undefined}
                role="option"
                aria-selected={isActive}
                onMouseDown={(e) => {
                  e.preventDefault();
                  commitSelection(item);
                }}
                onMouseEnter={() => setActiveIndex(idx)}
                style={{
                  padding: '0.5rem 0.75rem',
                  borderRadius: '6px',
                  fontSize: '0.88rem',
                  cursor: 'pointer',
                  background: isActive ? 'var(--purple-50)' : 'transparent',
                  color: isActive ? 'var(--purple-700)' : 'var(--navy-900)',
                  fontWeight: isActive ? 600 : 400,
                }}
              >
                {item}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
