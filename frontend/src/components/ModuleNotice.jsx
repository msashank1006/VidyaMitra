import { Info } from 'lucide-react';

export default function ModuleNotice({ message }) {
  return (
    <div className="notice-banner" role="status">
      <Info size={18} style={{ flexShrink: 0, marginTop: '2px' }} />
      <div>
        <strong>Frontend Foundation (Phase 4):</strong>{' '}
        {message ||
          'This module layout is ready. Real data persistence and AI responses will be connected when the FastAPI backend and GroqCloud services are integrated in upcoming phases.'}
      </div>
    </div>
  );
}
