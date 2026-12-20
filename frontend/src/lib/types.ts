// Shapes returned by the API. They mirror backend/app/schemas; the server is the source of truth.

export interface User {
  id: string;
  email: string;
  display_name: string;
  avatar_url: string | null;
  theme_preference: "dark" | "light";
  email_verified: boolean;
  roles: string[];
}

export interface Course {
  id: string;
  slug: string;
  title: string;
  description: string | null;
  level: "beginner" | "intermediate" | "advanced";
  is_free: boolean;
}

export interface CoursePage {
  items: Course[];
  page: number;
  page_size: number;
  total: number;
}

export interface LearningPath {
  id: string;
  slug: string;
  title: string;
  description: string | null;
}

export interface OutlineLesson {
  id: string;
  title: string;
  slug: string;
  estimated_minutes: number | null;
}
export interface OutlineChapter {
  id: string;
  title: string;
  lessons: OutlineLesson[];
}
export interface OutlineModule {
  id: string;
  title: string;
  description: string | null;
  chapters: OutlineChapter[];
}
export interface CourseDetail extends Course {
  modules: OutlineModule[];
  quizzes: OutlineQuiz[];
}

export interface Progress {
  total_lessons: number;
  completed_lessons: number;
  percent: number;
  resume_lesson_id: string | null;
}
export interface Enrollment extends Progress {
  course_id: string;
  slug: string;
  title: string;
  level: string;
  enrolled_at: string;
  completed_at: string | null;
}

export interface Dashboard {
  enrollments: Enrollment[];
  completed_lessons_total: number;
  streak_days: number;
  quiz_summary: { attempts: number; passed: number; average_percent: number | null };
}

export interface MessageOut {
  message: string;
}

export interface LessonExample {
  id: string;
  title: string;
  language: string;
  code: string;
  explanation: string | null;
}
export interface LessonResource {
  id: string;
  title: string;
  kind: string;
  url: string;
}
export interface Lesson {
  id: string;
  course_id: string;
  title: string;
  content_md: string;
  estimated_minutes: number | null;
  examples: LessonExample[];
  resources: LessonResource[];
  previous_lesson_id: string | null;
  next_lesson_id: string | null;
  completed: boolean;
  bookmarked: boolean;
  last_position: number | null;
}

export interface OutlineQuiz {
  id: string;
  title: string;
  lesson_id: string | null;
}
export interface QuizInfo {
  id: string;
  title: string;
  question_count: number;
  time_limit_seconds: number | null;
  max_attempts: number | null;
  attempts_used: number;
  attempts_left: number | null;
  pass_percent: number;
  best_percent: number | null;
}
export interface QuizQuestion {
  id: string;
  type: "single" | "multiple" | "true_false" | "fill_blank";
  prompt: string;
  points: number;
  options: { id: string; text: string }[];
}
export interface AttemptStart {
  attempt_id: string;
  quiz_id: string;
  started_at: string;
  deadline: string | null;
  questions: QuizQuestion[];
}
export interface QuestionResult {
  question_id: string;
  prompt: string;
  correct: boolean;
  points_earned: number;
  points: number;
  explanation: string | null;
  your_answer: string[] | string | null;
  correct_option_ids: string[] | null;
  accepted_answers: string[] | null;
}
export interface QuizResult {
  attempt_id: string;
  quiz_id: string;
  quiz_title: string;
  score: number;
  max_score: number;
  percent: number;
  passed: boolean;
  submitted_at: string | null;
  expired: boolean;
  pass_percent: number;
  attempts_left: number | null;
  questions: QuestionResult[];
}

export interface Plan {
  id: string;
  key: string;
  name: string;
  price_minor: number;
  currency: string;
  interval: "month" | "year" | null;
  features: Record<string, unknown> | null;
}
export interface Instructions {
  available: boolean;
  method: string;
  account_number: string;
  account_title: string;
  support_whatsapp: string;
  support_email: string;
  steps: string[];
}
export interface Payment {
  id: string;
  plan_name: string;
  provider_reference: string;
  amount_minor: number;
  currency: string;
  status: "pending" | "paid" | "failed" | string;
  created_at: string;
  verified_at: string | null;
  reason: string | null;
}
export interface SubscriptionState {
  active: boolean;
  plan_name: string | null;
  expires_at: string | null;
}

export interface Overview {
  users: number;
  active_users: number;
  enrollments: number;
  published_courses: number;
  published_lessons: number;
  lesson_completions: number;
  quiz_attempts: number;
  code_submissions: number;
  unanswered_questions: number;
}
export interface AdminPayment extends Payment {
  user_id: string;
  student_name: string;
  sender_number: string | null;
}

export interface AdminCourse {
  id: string;
  slug: string;
  title: string;
  description: string | null;
  level: string;
  is_free: boolean;
  status: string;
  current_version: number;
  learning_path_id: string | null;
}
export interface TreeLesson { id: string; title: string; status: string }
export interface TreeChapter { id: string; title: string; status: string; lessons: TreeLesson[] }
export interface TreeModule { id: string; title: string; status: string; chapters: TreeChapter[] }
export interface CourseTree { course: AdminCourse; modules: TreeModule[] }
export interface AdminLesson {
  id: string;
  chapter_id: string;
  slug: string;
  title: string;
  content_md: string;
  estimated_minutes: number | null;
  sort_order: number;
  status: string;
}

export interface ProjectSummary { id: string; slug: string; title: string; category: string; difficulty: string }
export interface Submission {
  id: string;
  project_id: string;
  repo_or_file_url: string;
  status: "submitted" | "approved" | "changes_requested" | string;
  feedback: string | null;
  created_at: string;
  reviewed_at: string | null;
}
export interface ProjectDetail extends ProjectSummary {
  requirements_md: string;
  criteria: string[];
  my_submissions: Submission[];
  can_submit: boolean;
  cannot_submit_reason: string | null;
}
export interface Eligibility {
  eligible: boolean;
  reasons: string[];
  total_lessons: number;
  completed_lessons: number;
  quizzes_total: number;
  quizzes_passed: number;
  certificate_code: string | null;
}
export interface Certificate {
  id: string;
  code: string;
  course_title: string;
  course_slug: string;
  holder_name: string;
  issued_at: string;
  revoked: boolean;
}
export interface VerifyResult {
  valid: boolean;
  holder_name: string;
  course_title: string;
  issued_at: string;
  revoked_at: string | null;
}

export interface AdminPlan extends Plan {
  is_active: boolean;
}
