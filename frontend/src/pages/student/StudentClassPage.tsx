import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'

import { listMyClasses, type MyAssignment } from '../../api/classes'
import { LANGUAGE_LABEL } from '../../api/client'
import { PageHead } from '../../components/PageHead'
import { QueryState } from '../../components/QueryState'
import TaskCard from './TaskCard'

/** 학생 입장 후 첫 화면: 클래스별 과제 카드 + 끝난 과제 */
export default function StudentClassPage() {
  const mine = useQuery({ queryKey: ['my-classes'], queryFn: listMyClasses })
  const classes = mine.data ?? []
  const isDone = (a: MyAssignment) => a.status === 'RELEASED' || a.finished_at !== null
  const open = classes.flatMap((c) => c.assignments.filter((a) => !isDone(a)))
  // 끝난 과제: 이해 확인까지 냈거나 결과가 공개된 과제, 최근에 끝난 순
  const done = classes
    .flatMap((c) => c.assignments.filter(isDone).map((a) => ({ a, cls: c.class_name })))
    .sort((x, y) => (y.a.finished_at ?? '').localeCompare(x.a.finished_at ?? ''))

  return (
    <>
      <PageHead
        eyebrow="My assignments"
        title="내 과제"
        actions={<Link className="btn" to="/student/join">+ 다른 클래스 참여</Link>}
      />
      <main className="wrap page">
        <QueryState isPending={mine.isPending} error={mine.error} />
        {mine.data && classes.length === 0 && (
          <div className="panel empty-box">아직 참여한 수업이 없어요. <Link to="/student/join">수업 코드로 입장</Link>해 주세요.</div>
        )}
        {mine.data && classes.length > 0 && (
          <>
            <div className="sec-h"><h2>진행 중인 과제</h2></div>
            {open.length === 0 && classes.every((c) => c.enrollment_status === 'APPROVED') && (
              <div className="panel empty-box">진행 중인 과제가 없어요.</div>
            )}
            {/* 분반 이름은 카드 안에 — 클래스가 여러 개여도 과제만 한 줄로 이어진다 */}
            <div className="stack" style={{ marginBottom: 24 }}>
              {classes.filter((c) => c.enrollment_status === 'PENDING').map((c) => (
                <div key={c.class_id} className="status wait">{c.class_name} · 교수자가 참여 요청을 수락하면 과제가 보여요.</div>
              ))}
              {classes.flatMap((c) => c.assignments.filter((a) => !isDone(a)).map((a) => (
                <TaskCard key={a.seq} assignment={a} className={c.class_name} />
              )))}
            </div>
          </>
        )}
        {mine.data && classes.length > 0 && (
          <>
            <div className="sec-h"><h2>끝난 과제</h2></div>
            {done.length === 0 ? (
              <div className="panel empty-box">아직 끝난 과제가 없어요. 이해 확인까지 내면 여기로 옮겨지고, 교수자가 결과를 공개하면 내 리포트를 볼 수 있어요.</div>
            ) : (
              <div className="panel card-tbl">
                <table>
                  <thead><tr><th>과제</th><th>클래스</th><th>점수</th><th /></tr></thead>
                  <tbody>
                    {done.map(({ a, cls }) => (
                      <tr key={a.seq}>
                        <td><b>{a.title}</b> <span className="note">{LANGUAGE_LABEL[a.language]}</span></td>
                        <td>{cls}</td>
                        <td>{a.status === 'RELEASED' ? (a.score_text ?? '-') : <span className="note">리포트 공개 전</span>}</td>
                        <td style={{ textAlign: 'right' }}>
                          {a.status === 'RELEASED' ? (
                            <Link className="btn sm" to={`/student/assignments/${a.seq}/report`}>내 리포트</Link>
                          ) : (
                            <button className="btn sm" disabled>결과 기다리는 중</button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </main>
    </>
  )
}
