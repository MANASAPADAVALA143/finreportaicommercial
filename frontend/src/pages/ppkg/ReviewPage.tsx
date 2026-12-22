import { useState } from 'react';
import type { Approval, Review } from './api';
import { Card, Empty, ErrorNote, Pill, Table, button, buttonPlain, input, useAction, useLoad, usePpkg, useTaskChoice } from './shared';

export default function ReviewPage() {
  const { api, me, nameOf } = usePpkg();
  const { task, tasks, picker } = useTaskChoice();
  const reviews = useLoad(() => api.get<Review[]>('/nav-reviews'), 'reviews');
  const approvals = useLoad(() => api.get<Approval[]>('/nav-approvals'), 'approvals');
  const action = useAction(() => { tasks.reload(); reviews.reload(); approvals.reload(); });
  const [notes, setNotes] = useState('');

  const senior = me.role === 'MANAGER' || me.role === 'PARTNER';
  const mine = (reviews.data ?? []).filter((r) => r.nav_task_id === task?.id);
  const latest = mine[0];
  const approvalOf = (r: Review) => approvals.data?.find((a) => a.nav_review_id === r.id);
  const open = latest && task?.status === 'UNDER_REVIEW';

  const decide = (outcome: 'APPROVED' | 'REJECTED') =>
    action.run(async () => {
      await api.patch(`/nav-reviews/${latest.id}`, { outcome, notes: notes || null });
      if (outcome === 'REJECTED' && notes.trim()) {
        await api.post('/nav-rejection-reasons', { nav_review_id: latest.id, reason: notes });
      }
      setNotes('');
    });

  return (
    <>
      {picker}
      <ErrorNote message={action.error || reviews.error || approvals.error} />
      {!task && <Empty>Choose a NAV task.</Empty>}
      {task && (
        <Card title="Review and approval">
          {task.status === 'SUBMITTED' && (
            <button className={button} disabled={!senior || action.busy}
              onClick={() => void action.run(() => api.post('/nav-reviews', { nav_task_id: task.id }))}>Start manager review</button>
          )}
          {open && latest.outcome === 'PENDING' && latest.reviewer_user_id === me.user_id && (
            <div className="flex flex-wrap items-center gap-2">
              <input aria-label="Review notes" placeholder="Notes (reason if rejecting)" className={`${input} min-w-80`}
                value={notes} onChange={(e) => setNotes(e.target.value)} />
              <button className={button} disabled={action.busy} onClick={() => void decide('APPROVED')}>Approve review</button>
              <button className={buttonPlain} disabled={action.busy || !notes.trim()} onClick={() => void decide('REJECTED')}>Reject</button>
            </div>
          )}
          {open && latest.outcome === 'PENDING' && latest.reviewer_user_id !== me.user_id && (
            <Empty>Waiting for {nameOf(latest.reviewer_user_id)} to finish the review.</Empty>
          )}
          {open && latest.outcome === 'APPROVED' && (
            me.role === 'PARTNER' && latest.reviewer_user_id !== me.user_id ? (
              <button className={button} disabled={action.busy}
                onClick={() => void action.run(() => api.post('/nav-approvals', { nav_review_id: latest.id }))}>Give partner approval</button>
            ) : <Empty>Waiting for partner approval from a partner who did not review it.</Empty>
          )}
          {['NOT_STARTED', 'IN_PROGRESS'].includes(task.status) && <Empty>This task has not been submitted for review.</Empty>}

          <div className="mt-4">
            {mine.length ? (
              <Table head={['Reviewer', 'Outcome', 'Notes', 'Partner approval']} rows={mine.map((r) => {
                const a = approvalOf(r);
                return [
                  nameOf(r.reviewer_user_id),
                  <Pill value={r.outcome} />,
                  r.notes ?? '',
                  a ? `${nameOf(a.approver_user_id)}, ${new Date(a.created_at).toLocaleString()}` : '—',
                ];
              })} />
            ) : <Empty>No reviews yet.</Empty>}
          </div>
        </Card>
      )}
    </>
  );
}
