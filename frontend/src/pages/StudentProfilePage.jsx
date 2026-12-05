import { useState } from 'react';
import PageHeader from '../components/PageHeader';
import ModuleNotice from '../components/ModuleNotice';

export default function StudentProfilePage() {
  const [profile, setProfile] = useState({
    fullName: '',
    education: '',
    targetRole: '',
    careerInterests: '',
    availableHours: '',
  });

  const handleChange = (e) => {
    setProfile((prev) => ({ ...prev, [e.target.name]: e.target.value }));
  };

  const handleSubmit = (e) => {
    e.preventDefault();
  };

  return (
    <div>
      <PageHeader
        title="Student Profile"
        subtitle="Manage your academic background, target job roles, and career preferences."
      />

      <ModuleNotice message="Profile saving will persist to SQLite via PUT /api/profile in Phase 8." />

      <div className="card" style={{ maxWidth: '760px' }}>
        <form onSubmit={handleSubmit}>
          <div className="grid-2">
            <div className="form-group">
              <label className="form-label" htmlFor="prof-name">Full Name</label>
              <input
                id="prof-name"
                name="fullName"
                className="form-input"
                placeholder="Your full name"
                value={profile.fullName}
                onChange={handleChange}
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="prof-edu">Education / Degree</label>
              <input
                id="prof-edu"
                name="education"
                className="form-input"
                placeholder="e.g., B.Tech Computer Science"
                value={profile.education}
                onChange={handleChange}
              />
            </div>
          </div>

          <div className="grid-2">
            <div className="form-group">
              <label className="form-label" htmlFor="prof-role">Target Job Role</label>
              <input
                id="prof-role"
                name="targetRole"
                className="form-input"
                placeholder="e.g., Backend Python Developer"
                value={profile.targetRole}
                onChange={handleChange}
              />
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="prof-hours">Weekly Preparation Hours</label>
              <input
                id="prof-hours"
                name="availableHours"
                type="number"
                className="form-input"
                placeholder="e.g., 10"
                value={profile.availableHours}
                onChange={handleChange}
              />
            </div>
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="prof-interests">Career Interests &amp; Goals</label>
            <textarea
              id="prof-interests"
              name="careerInterests"
              rows={3}
              className="form-textarea"
              placeholder="Describe the domains or roles you are preparing for..."
              value={profile.careerInterests}
              onChange={handleChange}
            />
          </div>

          <button type="submit" className="btn btn-primary">
            Save Profile (Preview)
          </button>
        </form>
      </div>
    </div>
  );
}
