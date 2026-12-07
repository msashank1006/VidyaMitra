import { useEffect, useState } from 'react';
import { Camera, Trash2, Upload, X, ZoomIn } from 'lucide-react';
import { deleteProfileAvatar, resolveAvatarSrc, uploadProfileAvatar } from '../services/api';
import AuroraModal from './AuroraModal';

function getInitials(name = '') {
  const parts = String(name || 'Student')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length === 0) return 'S';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export function ProfileAvatar({ name = 'Student', avatarUrl = '', size = 40, border = true, className = '' }) {
  const [imgFailed, setImgFailed] = useState(false);
  const resolvedSrc = resolveAvatarSrc(avatarUrl);

  useEffect(() => {
    setImgFailed(false);
  }, [resolvedSrc]);

  const showImg = Boolean(resolvedSrc) && !imgFailed;
  const fontSize = Math.max(11, Math.round(size * 0.38));

  return (
    <span
      className={`profile-avatar ${border ? 'profile-avatar--bordered' : ''} ${className}`.trim()}
      style={{ width: `${size}px`, height: `${size}px`, fontSize: `${fontSize}px` }}
    >
      {showImg ? (
        <img
          src={resolvedSrc}
          alt={`${name}'s avatar`}
          className="profile-avatar-img"
          onError={() => setImgFailed(true)}
        />
      ) : (
        <span aria-hidden="true">{getInitials(name)}</span>
      )}
    </span>
  );
}

const ALLOWED_MIMES = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_AVATAR_BYTES = 5 * 1024 * 1024;

export function AvatarUploadModal({
  isOpen,
  onClose,
  currentAvatarUrl = '',
  name = 'Student',
  onAvatarUpdated,
}) {
  const [selectedFile, setSelectedFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState('');
  const [zoom, setZoom] = useState(1.0);
  const [offsetX, setOffsetX] = useState(0.0);
  const [offsetY, setOffsetY] = useState(0.0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!selectedFile) {
      setPreviewUrl('');
      return undefined;
    }
    const objUrl = URL.createObjectURL(selectedFile);
    setPreviewUrl(objUrl);
    return () => URL.revokeObjectURL(objUrl);
  }, [selectedFile]);

  const handleFilePick = (file) => {
    setError('');
    if (!file) return;
    const lower = file.name.toLowerCase();
    const extOk = lower.endsWith('.jpg') || lower.endsWith('.jpeg') || lower.endsWith('.png') || lower.endsWith('.webp');
    if (!extOk || (file.type && !ALLOWED_MIMES.includes(file.type.toLowerCase()))) {
      setError('Please select a JPEG, PNG, or WebP image (SVG and non-image files are blocked).');
      return;
    }
    if (file.size > MAX_AVATAR_BYTES) {
      setError('Image size exceeds the 5 MB limit.');
      return;
    }
    setSelectedFile(file);
    setZoom(1.0);
    setOffsetX(0.0);
    setOffsetY(0.0);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (!selectedFile || saving) return;
    setError('');
    setSaving(true);
    try {
      const profile = await uploadProfileAvatar({
        file: selectedFile,
        offsetX,
        offsetY,
        zoom,
      });
      onAvatarUpdated?.(profile);
      setSelectedFile(null);
      onClose();
    } catch (err) {
      setError(err.message || 'Unable to upload profile picture.');
    } finally {
      setSaving(false);
    }
  };

  const handleRemove = async () => {
    if (saving) return;
    setError('');
    setSaving(true);
    try {
      const profile = await deleteProfileAvatar();
      onAvatarUpdated?.(profile);
      setSelectedFile(null);
      onClose();
    } catch (err) {
      setError(err.message || 'Unable to remove profile picture.');
    } finally {
      setSaving(false);
    }
  };

  const displaySrc = previewUrl || resolveAvatarSrc(currentAvatarUrl);

  return (
    <AuroraModal
      isOpen={isOpen}
      onClose={onClose}
      ariaLabelledBy="avatar-modal-title"
      disableClose={saving}
      maxWidth="520px"
    >
      <div className="modal-header-row">
        <h2 id="avatar-modal-title" className="card-title" style={{ margin: 0, display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Camera size={19} color="var(--electric-purple-deep)" />
          <span>Manage Profile Picture</span>
        </h2>
        <button
          type="button"
          className="btn btn-secondary"
          style={{ padding: '0.35rem 0.55rem' }}
          onClick={onClose}
          disabled={saving}
          aria-label="Close avatar modal"
        >
          <X size={16} />
        </button>
      </div>

        {error && (
          <div role="alert" className="alert-banner alert-error">
            {error}
          </div>
        )}

        <form onSubmit={handleSave}>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '0.85rem', marginBottom: '1rem' }}>
            <div className="avatar-crop-preview">
              {displaySrc ? (
                <img
                  src={displaySrc}
                  alt="Avatar preview"
                  style={{
                    width: '100%',
                    height: '100%',
                    objectFit: 'cover',
                    transform: `scale(${zoom}) translate(${-offsetX * 18}%, ${-offsetY * 18}%)`,
                    transition: 'transform 120ms ease-out',
                  }}
                />
              ) : (
                <ProfileAvatar name={name} size={132} border={false} />
              )}
            </div>

            <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
              <Upload size={15} />
              <span>{selectedFile ? 'Choose Another Photo' : 'Select JPEG, PNG or WebP (max 5 MB)'}</span>
              <input
                aria-label="Upload profile photo"
                type="file"
                accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                onChange={(e) => handleFilePick(e.target.files?.[0] || null)}
                style={{ display: 'none' }}
              />
            </label>
          </div>

          {selectedFile && (
            <div className="card card-pastel-ice" style={{ padding: '0.85rem 1rem', marginBottom: '1rem' }}>
              <div className="form-group" style={{ marginBottom: '0.5rem' }}>
                <label className="form-label" htmlFor="avatar-zoom" style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                  <ZoomIn size={14} /> Zoom ({zoom.toFixed(1)}x)
                </label>
                <input
                  id="avatar-zoom"
                  type="range"
                  min={1}
                  max={2.6}
                  step={0.1}
                  value={zoom}
                  onChange={(e) => setZoom(Number(e.target.value))}
                  style={{ width: '100%' }}
                />
              </div>
              <div className="grid-2" style={{ gap: '0.65rem' }}>
                <div>
                  <label className="form-label" htmlFor="avatar-ox">Horizontal</label>
                  <input
                    id="avatar-ox"
                    type="range"
                    min={-1}
                    max={1}
                    step={0.1}
                    value={offsetX}
                    onChange={(e) => setOffsetX(Number(e.target.value))}
                    style={{ width: '100%' }}
                  />
                </div>
                <div>
                  <label className="form-label" htmlFor="avatar-oy">Vertical</label>
                  <input
                    id="avatar-oy"
                    type="range"
                    min={-1}
                    max={1}
                    step={0.1}
                    value={offsetY}
                    onChange={(e) => setOffsetY(Number(e.target.value))}
                    style={{ width: '100%' }}
                  />
                </div>
              </div>
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '0.6rem' }}>
            {currentAvatarUrl ? (
              <button type="button" className="btn btn-secondary" style={{ color: 'var(--danger)' }} onClick={handleRemove} disabled={saving}>
                <Trash2 size={15} />
                <span>Remove Photo</span>
              </button>
            ) : (
              <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)', alignSelf: 'center' }}>
                EXIF/location metadata is stripped automatically.
              </span>
            )}
            <div style={{ display: 'flex', gap: '0.5rem', marginLeft: 'auto' }}>
              <button type="button" className="btn btn-secondary" onClick={onClose} disabled={saving}>
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={!selectedFile || saving}>
                {saving ? 'Saving...' : 'Save Photo'}
              </button>
            </div>
          </div>
        </form>
    </AuroraModal>
  );
}
