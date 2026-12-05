import { useCallback, useEffect, useState } from 'react';
import { Plus, Trash2, RefreshCw } from 'lucide-react';
import AutocompleteInput from '../components/AutocompleteInput';
import PageHeader from '../components/PageHeader';
import { useAuth } from '../context/AuthContext';
import {
  BRANCHES,
  DEGREES,
  INDUSTRIES,
  LOCATIONS,
  SOFT_SKILLS,
  TARGET_ROLES,
  TECHNICAL_SKILLS,
} from '../data/profileSuggestions';
import { addSkill, deleteSkill, getProfile, updateProfile } from '../services/api';

const EMPTY_FORM = {
  full_name: '',
  location: '',
  bio: '',
  college: '',
  education: '',
  branch: '',
  current_year: '',
  graduation_year: '',
  academic_score: '',
  score_scale: 'cgpa_10',
  target_role: '',
  preferred_industry: '',
  career_interests: '',
  experience_level: '',
  preferred_work_location: '',
  available_hours_per_week: 0,
  github_url: '',
  linkedin_url: '',
  portfolio_url: '',
};

export default function StudentProfilePage() {
  const { restoreSession } = useAuth();
  const [form, setForm] = useState(EMPTY_FORM);
  const [readOnlyMeta, setReadOnlyMeta] = useState({ email: '', mobile_masked: '' });
  const [skills, setSkills] = useState([]);
  const [completion, setCompletion] = useState({
    percentage: 0,
    completed_fields: 0,
    total_fields: 12,
    missing_suggestions: [],
  });

  const [newSkillName, setNewSkillName] = useState('');
  const [newSkillCategory, setNewSkillCategory] = useState('technical');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [skillBusy, setSkillBusy] = useState(false);
  const [isDirty, setIsDirty] = useState(false);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const applyServerProfile = useCallback((data) => {
    setForm({
      full_name: data.full_name || '',
      location: data.location || '',
      bio: data.bio || '',
      college: data.college || '',
      education: data.education || '',
      branch: data.branch || '',
      current_year: data.current_year || '',
      graduation_year: data.graduation_year ?? '',
      academic_score: data.academic_score ?? '',
      score_scale: data.score_scale || 'cgpa_10',
      target_role: data.target_role || '',
      preferred_industry: data.preferred_industry || '',
      career_interests: data.career_interests || '',
      experience_level: data.experience_level || '',
      preferred_work_location: data.preferred_work_location || '',
      available_hours_per_week: data.available_hours_per_week ?? 0,
      github_url: data.github_url || '',
      linkedin_url: data.linkedin_url || '',
      portfolio_url: data.portfolio_url || '',
    });
    setReadOnlyMeta({
      email: data.email || '',
      mobile_masked: data.mobile_masked || '',
    });
    setSkills(data.skills || []);
    setCompletion(
      data.completion || {
        percentage: 0,
        completed_fields: 0,
        total_fields: 12,
        missing_suggestions: [],
      }
    );
    setIsDirty(false);
  }, []);

  const loadProfile = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await getProfile();
      applyServerProfile(data);
    } catch (err) {
      setError(err.message || 'Unable to load student profile.');
    } finally {
      setLoading(false);
    }
  }, [applyServerProfile]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  useEffect(() => {
    const handleBeforeUnload = (e) => {
      if (isDirty) {
        e.preventDefault();
        e.returnValue = '';
      }
    };
    window.addEventListener('beforeunload', handleBeforeUnload);
    return () => window.removeEventListener('beforeunload', handleBeforeUnload);
  }, [isDirty]);

  const handleChange = (e) => {
    const { name, value } = e.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    setIsDirty(true);
    setSuccess('');
  };

  const handleSaveProfile = async (e) => {
    e.preventDefault();
    if (saving) return;
    setError('');
    setSuccess('');

    if (form.full_name.trim().length < 2) {
      setError('Full name must be at least 2 characters.');
      return;
    }

    setSaving(true);
    try {
      const payload = {
        ...form,
        full_name: form.full_name.trim(),
        graduation_year: form.graduation_year === '' ? null : Number(form.graduation_year),
        academic_score: form.academic_score === '' ? null : Number(form.academic_score),
        available_hours_per_week:
          form.available_hours_per_week === '' ? 0 : Number(form.available_hours_per_week),
      };
      const updated = await updateProfile(payload);
      applyServerProfile(updated);
      setSuccess('Profile saved successfully.');
      await restoreSession().catch(() => null);
    } catch (err) {
      setError(err.message || 'Failed to save profile.');
    } finally {
      setSaving(false);
    }
  };

  const handleAddSkill = async (e) => {
    e.preventDefault();
    if (skillBusy || !newSkillName.trim()) return;
    setError('');
    setSuccess('');
    setSkillBusy(true);
    try {
      await addSkill({ skillName: newSkillName.trim(), category: newSkillCategory });
      setNewSkillName('');
      const refreshed = await getProfile();
      setSkills(refreshed.skills || []);
      setCompletion(refreshed.completion);
      setSuccess('Skill added to your profile.');
    } catch (err) {
      setError(err.message || 'Unable to add skill.');
    } finally {
      setSkillBusy(false);
    }
  };

  const handleDeleteSkill = async (skillId) => {
    if (skillBusy) return;
    setError('');
    setSuccess('');
    setSkillBusy(true);
    try {
      await deleteSkill(skillId);
      const refreshed = await getProfile();
      setSkills(refreshed.skills || []);
      setCompletion(refreshed.completion);
      setSuccess('Skill removed.');
    } catch (err) {
      setError(err.message || 'Unable to remove skill.');
    } finally {
      setSkillBusy(false);
    }
  };

  if (loading) {
    return (
      <div>
        <PageHeader title="Student Profile" subtitle="Loading your profile..." />
        <div className="card">Loading profile details...</div>
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title="Student Profile"
        subtitle="Manage your personal, academic, and career details."
        action={
          <button type="button" className="btn btn-secondary" onClick={loadProfile} disabled={saving}>
            <RefreshCw size={16} />
            <span>Refresh</span>
          </button>
        }
      />

      {/* Profile Completion Card */}
      <div className="card" style={{ marginBottom: '1.25rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
          <strong>Profile Completion: {completion.percentage}%</strong>
          <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>
            {completion.completed_fields} / {completion.total_fields} fields
          </span>
        </div>
        <div
          role="progressbar"
          aria-valuenow={completion.percentage}
          aria-valuemin={0}
          aria-valuemax={100}
          style={{ width: '100%', height: '8px', background: 'var(--border-color)', borderRadius: '999px', overflow: 'hidden' }}
        >
          <div
            style={{
              width: `${completion.percentage}%`,
              height: '100%',
              background: 'linear-gradient(90deg, var(--purple-600), #4f46e5)',
            }}
          />
        </div>
        {completion.missing_suggestions.length > 0 && (
          <p style={{ margin: '0.65rem 0 0', fontSize: '0.84rem', color: 'var(--text-muted)' }}>
            Suggestions: {completion.missing_suggestions.slice(0, 4).join(' • ')}
          </p>
        )}
      </div>

      {isDirty && (
        <div role="status" className="notice-banner" style={{ marginBottom: '1rem' }}>
          You have unsaved profile changes. Click <strong>Save Profile</strong> to store them.
        </div>
      )}

      {success && (
        <div
          role="status"
          style={{
            padding: '0.85rem 1rem',
            borderRadius: 'var(--radius-sm)',
            background: 'var(--success-bg)',
            color: 'var(--success)',
            marginBottom: '1rem',
            fontWeight: 500,
          }}
        >
          {success}
        </div>
      )}

      {error && (
        <div
          role="alert"
          style={{
            padding: '0.85rem 1rem',
            borderRadius: 'var(--radius-sm)',
            background: '#fef2f2',
            color: '#b91c1c',
            border: '1px solid #fecaca',
            marginBottom: '1rem',
          }}
        >
          {error}
        </div>
      )}

      <form onSubmit={handleSaveProfile} className="card" style={{ marginBottom: '1.5rem' }}>
        <h2 className="card-title">Personal Information</h2>
        <div className="grid-3">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-name">Full Name</label>
            <input
              id="prof-name"
              name="full_name"
              className="form-input"
              value={form.full_name}
              onChange={handleChange}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-email">Registered Email (Read-only)</label>
            <input id="prof-email" className="form-input" value={readOnlyMeta.email} disabled readOnly />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-mobile">Verified Mobile (Read-only)</label>
            <input id="prof-mobile" className="form-input" value={readOnlyMeta.mobile_masked} disabled readOnly />
          </div>
        </div>

        <div className="grid-2">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-location">Location</label>
            <AutocompleteInput
              id="prof-location"
              name="location"
              placeholder="e.g., Bengaluru, Karnataka"
              value={form.location}
              onChange={handleChange}
              suggestions={LOCATIONS}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-hours">Weekly Preparation Hours</label>
            <input
              id="prof-hours"
              name="available_hours_per_week"
              type="number"
              min={0}
              max={168}
              className="form-input"
              value={form.available_hours_per_week}
              onChange={handleChange}
            />
          </div>
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="prof-bio">Professional Summary</label>
          <textarea
            id="prof-bio"
            name="bio"
            rows={3}
            className="form-textarea"
            placeholder="Brief summary of your background and strengths..."
            value={form.bio}
            onChange={handleChange}
          />
        </div>

        <h2 className="card-title" style={{ marginTop: '1.25rem' }}>Academic Information</h2>
        <div className="grid-3">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-college">College / University</label>
            <input
              id="prof-college"
              name="college"
              className="form-input"
              placeholder="University name"
              value={form.college}
              onChange={handleChange}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-degree">Degree</label>
            <AutocompleteInput
              id="prof-degree"
              name="education"
              placeholder="e.g., B.Tech, MCA, B.Sc"
              value={form.education}
              onChange={handleChange}
              suggestions={DEGREES}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-branch">Branch / Specialization</label>
            <AutocompleteInput
              id="prof-branch"
              name="branch"
              placeholder="e.g., Computer Science & Engineering"
              value={form.branch}
              onChange={handleChange}
              suggestions={BRANCHES}
            />
          </div>
        </div>

        <div className="grid-4">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-year">Current Year</label>
            <input
              id="prof-year"
              name="current_year"
              className="form-input"
              placeholder="e.g., 3rd Year"
              value={form.current_year}
              onChange={handleChange}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-grad">Graduation Year</label>
            <input
              id="prof-grad"
              name="graduation_year"
              type="number"
              min={1990}
              max={2040}
              className="form-input"
              placeholder="e.g., 2027"
              value={form.graduation_year}
              onChange={handleChange}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-score">CGPA / Score</label>
            <input
              id="prof-score"
              name="academic_score"
              type="number"
              step="0.01"
              min={0}
              max={100}
              className="form-input"
              placeholder="e.g., 8.5"
              value={form.academic_score}
              onChange={handleChange}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-scale">Score Scale</label>
            <select
              id="prof-scale"
              name="score_scale"
              className="form-select"
              value={form.score_scale}
              onChange={handleChange}
            >
              <option value="cgpa_10">CGPA (10-point)</option>
              <option value="percentage_100">Percentage (100%)</option>
              <option value="gpa_4">GPA (4-point)</option>
            </select>
          </div>
        </div>

        <h2 className="card-title" style={{ marginTop: '1.25rem' }}>Career Information &amp; Links</h2>
        <div className="grid-2">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-role">Target Job Role</label>
            <AutocompleteInput
              id="prof-role"
              name="target_role"
              placeholder="e.g., Backend Python Developer"
              value={form.target_role}
              onChange={handleChange}
              suggestions={TARGET_ROLES}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-industry">Preferred Industry</label>
            <AutocompleteInput
              id="prof-industry"
              name="preferred_industry"
              placeholder="e.g., FinTech, SaaS, AI"
              value={form.preferred_industry}
              onChange={handleChange}
              suggestions={INDUSTRIES}
            />
          </div>
        </div>

        <div className="grid-2">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-exp">Experience Level</label>
            <select
              id="prof-exp"
              name="experience_level"
              className="form-select"
              value={form.experience_level}
              onChange={handleChange}
            >
              <option value="">-- Select level --</option>
              <option value="student">Student</option>
              <option value="fresher">Fresher</option>
              <option value="0-1_years">0–1 Years</option>
              <option value="1-3_years">1–3 Years</option>
              <option value="3+_years">3+ Years</option>
            </select>
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-workloc">Preferred Work Location</label>
            <AutocompleteInput
              id="prof-workloc"
              name="preferred_work_location"
              placeholder="e.g., Remote, Hyderabad, Bengaluru"
              value={form.preferred_work_location}
              onChange={handleChange}
              suggestions={LOCATIONS}
            />
          </div>
        </div>

        <div className="form-group">
          <label className="form-label" htmlFor="prof-interests">Career Interests</label>
          <textarea
            id="prof-interests"
            name="career_interests"
            rows={2}
            className="form-textarea"
            placeholder="Domains or technologies you want to grow in..."
            value={form.career_interests}
            onChange={handleChange}
          />
        </div>

        <div className="grid-3">
          <div className="form-group">
            <label className="form-label" htmlFor="prof-github">GitHub URL</label>
            <input
              id="prof-github"
              name="github_url"
              type="url"
              className="form-input"
              placeholder="https://github.com/username"
              value={form.github_url}
              onChange={handleChange}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-linkedin">LinkedIn URL</label>
            <input
              id="prof-linkedin"
              name="linkedin_url"
              type="url"
              className="form-input"
              placeholder="https://linkedin.com/in/username"
              value={form.linkedin_url}
              onChange={handleChange}
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="prof-portfolio">Portfolio URL</label>
            <input
              id="prof-portfolio"
              name="portfolio_url"
              type="url"
              className="form-input"
              placeholder="https://yourportfolio.dev"
              value={form.portfolio_url}
              onChange={handleChange}
            />
          </div>
        </div>

        <button type="submit" className="btn btn-primary" disabled={saving}>
          {saving ? 'Saving Profile...' : 'Save Profile'}
        </button>
      </form>

      {/* Skills Section */}
      <div className="card">
        <h2 className="card-title">Skills ({skills.length})</h2>
        <form
          onSubmit={handleAddSkill}
          style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', marginBottom: '1rem' }}
        >
          <AutocompleteInput
            id="prof-skill-input"
            aria-label="New skill name"
            style={{ flex: '1 1 220px' }}
            placeholder="Add a technical or soft skill (e.g., Python, Communication)"
            value={newSkillName}
            onChange={(e) => setNewSkillName(e.target.value)}
            onSelectValue={(val) => setNewSkillName(val)}
            suggestions={newSkillCategory === 'soft' ? SOFT_SKILLS : TECHNICAL_SKILLS}
          />
          <select
            aria-label="Skill category"
            className="form-select"
            style={{ width: '160px' }}
            value={newSkillCategory}
            onChange={(e) => setNewSkillCategory(e.target.value)}
          >
            <option value="technical">Technical</option>
            <option value="soft">Soft Skill</option>
            <option value="tool">Tool</option>
            <option value="domain">Domain</option>
          </select>
          <button type="submit" className="btn btn-primary" disabled={skillBusy || !newSkillName.trim()}>
            <Plus size={16} />
            <span>Add Skill</span>
          </button>
        </form>

        {skills.length === 0 ? (
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', margin: 0 }}>
            No skills added yet. Add your technical and soft skills above.
          </p>
        ) : (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.55rem' }}>
            {skills.map((skill) => (
              <span
                key={skill.id}
                className="badge badge-purple"
                style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', padding: '0.4rem 0.75rem', fontSize: '0.84rem' }}
              >
                <span>
                  {skill.skill_name} <em style={{ opacity: 0.75 }}>({skill.category})</em>
                </span>
                <button
                  type="button"
                  onClick={() => handleDeleteSkill(skill.id)}
                  aria-label={`Remove ${skill.skill_name}`}
                  disabled={skillBusy}
                  style={{
                    background: 'none',
                    border: 'none',
                    color: 'inherit',
                    cursor: 'pointer',
                    padding: 0,
                    display: 'inline-flex',
                  }}
                >
                  <Trash2 size={14} />
                </button>
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
