import { Link } from 'react-router-dom';
import { FileCheck2, Target, Mic, Compass, Bot, ShieldCheck, Sparkles } from 'lucide-react';
import { AuroraWaveBackdrop, CareerJourneyBannerIllustration } from '../components/MidnightAuroraAssets';

const features = [
  {
    icon: FileCheck2,
    tone: 'card-pastel-ice',
    title: 'AI Resume Evaluator',
    desc: 'Upload PDF or DOCX resumes for structured section feedback and transparent scoring criteria.',
  },
  {
    icon: Target,
    tone: 'card-pastel-lavender',
    title: 'Skill Gap Analyzer',
    desc: 'Compare your demonstrated skills against target job roles and identify learning priorities.',
  },
  {
    icon: Mic,
    tone: 'card-pastel-mint',
    title: 'AI Interview Trainer',
    desc: 'Practice technical and HR mock interviews with structured rubric-based evaluation.',
  },
  {
    icon: Compass,
    tone: 'card-pastel-peach',
    title: 'Personalized Career Planner',
    desc: 'Generate weekly and monthly learning milestones tailored to your preparation time.',
  },
  {
    icon: Bot,
    tone: 'card-pastel-lavender',
    title: 'RAG Career Assistant',
    desc: 'Ask career questions grounded in curated placement, resume, and interview knowledge bases.',
  },
  {
    icon: ShieldCheck,
    tone: 'card-pastel-ice',
    title: 'Secure Student Workspace',
    desc: 'Protected accounts with mobile OTP verification and isolated student records.',
  },
];

export default function LandingPage() {
  return (
    <div>
      <section className="hero-section">
        <AuroraWaveBackdrop variant="hero" />
        <div className="hero-inner">
          <div>
            <span className="welcome-kicker">
              <Sparkles size={13} />
              <span>Generative AI Career Mentor</span>
            </span>
            <h1 className="hero-title">
              VidyaMitra — Your Intelligent Resume, Interview &amp; Career Planner
            </h1>
            <p className="hero-text">
              Understand your current capabilities, improve your resume with structured AI
              feedback, practice role-specific interviews, and follow a personalized learning
              roadmap.
            </p>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.85rem' }}>
              <Link to="/register" className="btn btn-primary">
                Create Student Account
              </Link>
              <Link to="/dashboard" className="btn btn-aurora-outline">
                Explore Student Workspace
              </Link>
            </div>
          </div>

          <div
            className="card"
            style={{
              background: 'rgba(16, 29, 53, 0.62)',
              borderColor: 'rgba(34, 211, 238, 0.28)',
              color: '#ffffff',
            }}
          >
            <CareerJourneyBannerIllustration />
            <h3 style={{ color: '#ffffff', marginTop: '0.75rem', marginBottom: '0.55rem' }}>
              Platform Modules
            </h3>
            <ul style={{ margin: 0, paddingLeft: '1.2rem', color: 'var(--soft-lavender)', lineHeight: 1.85 }}>
              <li>Resume Evaluation &amp; Section Feedback</li>
              <li>Role-Based Skill Gap Analysis</li>
              <li>Technical &amp; HR Mock Interviews</li>
              <li>Weekly &amp; Monthly Career Roadmaps</li>
              <li>RAG-Powered AI Career Assistant</li>
            </ul>
          </div>
        </div>
      </section>

      <section style={{ maxWidth: '1180px', margin: '0 auto', padding: '3.5rem 1.5rem' }}>
        <div style={{ textAlign: 'center', marginBottom: '2.25rem' }}>
          <h2 style={{ fontSize: '1.8rem', marginBottom: '0.5rem' }}>
            Everything You Need to Prepare with Clarity
          </h2>
          <p style={{ color: 'var(--text-secondary)', margin: 0 }}>
            Built with React, FastAPI, SQLite, GroqCloud, Hugging Face Embeddings, and ChromaDB.
          </p>
        </div>

        <div className="grid-3">
          {features.map((item) => {
            const Icon = item.icon;
            return (
              <div key={item.title} className={`card card-interactive ${item.tone}`}>
                <div className="stat-icon" style={{ marginBottom: '0.9rem' }}>
                  <Icon size={20} />
                </div>
                <h3 className="card-title">{item.title}</h3>
                <p style={{ margin: 0, color: 'var(--text-secondary)', fontSize: '0.92rem' }}>
                  {item.desc}
                </p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
