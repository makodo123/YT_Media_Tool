import time

from yt_media_tool.core.queue_manager import TASK_FINISHED, QueueManager
from yt_media_tool.core.task_models import MediaFormat, TaskStatus

from tests.conftest import wait_until

URL_A = "https://www.youtube.com/watch?v=aaaaaaaaaaa"
URL_B = "https://www.youtube.com/watch?v=bbbbbbbbbbb"
URL_C = "https://www.youtube.com/watch?v=ccccccccccc"
URL_D = "https://www.youtube.com/watch?v=ddddddddddd"
URL_E = "https://www.youtube.com/watch?v=eeeeeeeeeee"
BLOCK_1 = "https://www.youtube.com/watch?v=block000001"
BLOCK_2 = "https://www.youtube.com/watch?v=block000002"
FAIL = "https://www.youtube.com/watch?v=fail0000001"


def statuses(queue):
    return [t.status for t in queue.tasks()]


def idle(queue):
    return queue.is_idle


def test_tasks_run_in_queue_order(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory(paused=True)
    queue.add_tasks([spec_factory(u) for u in (URL_C, URL_A, URL_B)])
    queue.resume()
    assert wait_until(idle(queue))
    assert fake_downloader.started == [URL_C, URL_A, URL_B]
    assert statuses(queue) == [TaskStatus.COMPLETED] * 3


def test_move_changes_execution_order(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory(paused=True)
    a, b, c = queue.add_tasks([spec_factory(u) for u in (URL_A, URL_B, URL_C)])
    assert queue.move(c.id, -1)
    assert queue.move(c.id, -1)
    assert not queue.move(c.id, -1)  # 已在最前面
    assert [t.id for t in queue.tasks()] == [c.id, a.id, b.id]
    queue.resume()
    assert wait_until(idle(queue))
    assert fake_downloader.started == [URL_C, URL_A, URL_B]


def test_default_concurrency_is_one(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory()
    queue.add_tasks([spec_factory(BLOCK_1), spec_factory(BLOCK_2)])
    assert wait_until(lambda: fake_downloader.running == 1)
    assert queue.running_count() == 1
    assert statuses(queue) == [TaskStatus.DOWNLOADING, TaskStatus.WAITING]
    fake_downloader.release(BLOCK_1)
    fake_downloader.release(BLOCK_2)
    assert wait_until(idle(queue))
    assert fake_downloader.max_running == 1


def test_concurrency_can_be_raised_to_five_but_not_more(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory(max_concurrent=10)
    assert queue.max_concurrent == 5
    urls = [f"https://www.youtube.com/watch?v=block{i:06d}" for i in range(7)]
    queue.add_tasks([spec_factory(u) for u in urls])
    assert wait_until(lambda: fake_downloader.running == 5)
    assert sum(t.status is TaskStatus.WAITING for t in queue.tasks()) == 2
    for u in urls:
        fake_downloader.release(u)
    assert wait_until(idle(queue))
    assert fake_downloader.max_running == 5


def test_cancel_waiting_task(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory()
    running, waiting = queue.add_tasks([spec_factory(BLOCK_1), spec_factory(URL_A)])
    assert wait_until(lambda: queue.get(running.id).status is TaskStatus.DOWNLOADING)
    assert queue.cancel(waiting.id)
    assert queue.get(waiting.id).status is TaskStatus.CANCELLED
    assert queue.get(running.id).status is TaskStatus.DOWNLOADING  # 其他任務不受影響
    fake_downloader.release(BLOCK_1)
    assert wait_until(idle(queue))
    assert URL_A not in fake_downloader.started
    assert queue.get(running.id).status is TaskStatus.COMPLETED


def test_cancel_running_task_stops_it_and_queue_continues(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory()
    running, nxt = queue.add_tasks([spec_factory(BLOCK_1), spec_factory(URL_A)])
    assert wait_until(lambda: fake_downloader.running == 1)
    assert queue.cancel(running.id)
    assert wait_until(lambda: queue.get(running.id).status is TaskStatus.CANCELLED)
    assert wait_until(lambda: queue.get(nxt.id).status is TaskStatus.COMPLETED)
    assert queue.get(running.id).error_message == "已取消下載"


def test_cancel_finished_task_is_noop(queue_factory, spec_factory):
    queue = queue_factory()
    task = queue.add_task(spec_factory(URL_A))
    assert wait_until(idle(queue))
    assert not queue.cancel(task.id)
    assert queue.get(task.id).status is TaskStatus.COMPLETED


def test_cancel_all(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory(max_concurrent=2)
    queue.add_tasks([spec_factory(u) for u in (BLOCK_1, BLOCK_2, URL_A, URL_B)])
    assert wait_until(lambda: fake_downloader.running == 2)
    assert queue.cancel_all() == 4
    assert wait_until(lambda: all(s is TaskStatus.CANCELLED for s in statuses(queue)))
    assert not queue.has_active_tasks()
    assert URL_A not in fake_downloader.started


def test_failure_does_not_stop_queue_and_has_message(queue_factory, spec_factory):
    queue = queue_factory()
    failed, ok = queue.add_tasks([spec_factory(FAIL), spec_factory(URL_A)])
    assert wait_until(idle(queue))
    assert queue.get(failed.id).status is TaskStatus.FAILED
    assert "私人影片" in queue.get(failed.id).error_message
    assert queue.get(ok.id).status is TaskStatus.COMPLETED


def test_retry_failed_task(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory()
    failed, ok = queue.add_tasks([spec_factory(FAIL), spec_factory(URL_A)])
    assert wait_until(idle(queue))
    fake_downloader.started.clear()
    # 讓重試成功：把網址從失敗名單移除（FakeDownloader 依網址判斷）
    queue._tasks[failed.id].url = URL_B
    assert queue.retry(failed.id)
    assert wait_until(lambda: queue.get(failed.id).status is TaskStatus.COMPLETED)
    task = queue.get(failed.id)
    assert task.attempts == 2
    assert task.error_message == ""
    assert not queue.retry(ok.id)  # 已完成任務不可重試


def test_retry_moves_task_to_end(queue_factory, spec_factory):
    queue = queue_factory()
    failed = queue.add_task(spec_factory(FAIL))
    assert wait_until(idle(queue))
    queue.pause()
    later = queue.add_task(spec_factory(URL_A))
    queue.retry(failed.id)
    assert [t.id for t in queue.tasks()] == [later.id, failed.id]


def test_retry_failed_batch_and_cancelled(queue_factory, spec_factory):
    queue = queue_factory(paused=True)
    a, b = queue.add_tasks([spec_factory(URL_A), spec_factory(URL_B)])
    queue.cancel(a.id)
    queue.cancel(b.id)
    assert queue.retry(a.id)
    assert queue.get(a.id).status is TaskStatus.WAITING
    assert queue.retry_failed() == 0


def test_clear_completed_keeps_files_and_other_tasks(queue_factory, spec_factory, db, tmp_path):
    queue = queue_factory()
    done, failed = queue.add_tasks([spec_factory(URL_A), spec_factory(FAIL)])
    assert wait_until(idle(queue))
    output = queue.get(done.id).output_path
    assert queue.clear_completed() == 1
    assert queue.get(done.id) is None
    assert queue.get(failed.id) is not None
    assert db.get_task(done.id) is None
    from pathlib import Path

    assert Path(output).is_file()  # 清除紀錄不刪除檔案


def test_state_is_persisted_and_restored(db, fake_downloader, spec_factory):
    queue = QueueManager(db, fake_downloader)
    done, running, waiting = queue.add_tasks([spec_factory(URL_A), spec_factory(BLOCK_1), spec_factory(URL_B)])
    assert wait_until(lambda: queue.get(running.id).status is TaskStatus.DOWNLOADING)
    # 模擬程式異常結束：資料庫中留下「下載中」狀態，而且舊程式不會再寫入
    # （沒有停止寫入時，舊佇列的工作執行緒偶爾會在恢復之後又寫回「下載中」）
    with queue._lock:
        queue._closed = True
    assert db.get_task(running.id).status is TaskStatus.DOWNLOADING

    restored_queue = QueueManager(db, fake_downloader, paused=True)
    unfinished = restored_queue.restore()
    assert {t.id for t in unfinished} == {running.id, waiting.id}
    assert restored_queue.get(running.id).status is TaskStatus.WAITING
    assert restored_queue.get(done.id).status is TaskStatus.COMPLETED
    assert restored_queue.get(done.id).progress == 100  # 重新開啟後已完成的任務顯示 100%，不是 0%
    assert restored_queue.get(running.id).progress == 0 and restored_queue.get(waiting.id).progress == 0
    assert db.get_task(running.id).status is TaskStatus.WAITING
    fake_downloader.release(BLOCK_1)
    queue.shutdown(5)


def test_shutdown_interrupts_and_requeues_tasks(db, fake_downloader, spec_factory):
    queue = QueueManager(db, fake_downloader, max_concurrent=2)
    a, b, c = queue.add_tasks([spec_factory(BLOCK_1), spec_factory(BLOCK_2), spec_factory(URL_A)])
    assert wait_until(lambda: fake_downloader.running == 2)
    assert queue.shutdown(timeout=5)
    assert fake_downloader.running == 0
    assert not queue.has_active_tasks()
    for task in (a, b):
        assert db.get_task(task.id).status is TaskStatus.WAITING
    assert db.get_task(c.id).status is TaskStatus.WAITING
    assert URL_A not in fake_downloader.started
    try:
        queue.add_task(spec_factory(URL_B))
    except RuntimeError:
        pass
    else:
        raise AssertionError("關閉後不應接受新任務")


def test_history_written_only_when_enabled(queue_factory, spec_factory, db):
    queue = queue_factory(keep_history=False)
    queue.add_task(spec_factory(URL_A))
    assert wait_until(idle(queue))
    assert db.list_history() == []
    queue.keep_history = True
    queue.add_task(spec_factory(URL_B, MediaFormat.MP3, "320"))
    assert wait_until(idle(queue))
    history = db.list_history()
    assert len(history) == 1 and history[0]["media_format"] == "mp3"


def test_events_emitted_and_listener_errors_isolated(queue_factory, spec_factory):
    queue = queue_factory()
    seen = []
    queue.add_listener(lambda e, p: (_ for _ in ()).throw(RuntimeError("listener bug")))
    queue.add_listener(lambda e, p: seen.append(e))
    queue.add_task(spec_factory(URL_A))
    # 事件在釋放佇列鎖之後才送出，因此等待事件本身，而不是只等佇列閒置
    assert wait_until(lambda: TASK_FINISHED in seen)
    assert queue.progress().completed == 1


def test_overall_progress_excludes_failed_and_cancelled(queue_factory, spec_factory):
    queue = queue_factory()
    queue.add_tasks([spec_factory(URL_A), spec_factory(FAIL)])
    assert wait_until(idle(queue))
    progress = queue.progress()
    assert progress.total == 2 and progress.completed == 1 and progress.failed == 1
    assert progress.percent == 100.0  # 唯一要下載的任務已完成

    queue.pause()
    _waiting, cancelled = queue.add_tasks([spec_factory(URL_B), spec_factory(URL_C)])
    queue.cancel(cancelled.id)
    # 佇列閒置後加入的是新的一批：之前完成 / 失敗的不算；取消的也不算 → 只剩等待中的 0%
    progress = queue.progress()
    assert progress.percent == 0.0 and progress.batch_size == 1
    assert progress.batch_cancelled == 1 and progress.batch_failed == 0


def test_overall_progress_counts_only_current_batch(queue_factory, spec_factory, fake_downloader):
    """使用者回報：之前完成 7 部、正在下載 2 部（2.4%、6.3%）卻顯示 78%。整體進度只算這一批。"""
    queue = queue_factory()
    queue.add_tasks([spec_factory(URL_A), spec_factory(URL_B)])
    assert wait_until(idle(queue))
    assert queue.progress().percent == 100.0 and queue.progress().batch_size == 2

    queue.pause()
    first, second = queue.add_tasks([spec_factory(URL_C), spec_factory(URL_D)])
    assert queue.progress().percent == 0.0 and queue.progress().batch_size == 2
    queue._tasks[first.id].progress = 30.0
    assert queue.progress().percent == 15.0  # (30 + 0) / 2，不含之前完成的 2 部

    # 這一批還沒結束時再加入：併入同一批
    queue.add_task(spec_factory(URL_E))
    assert queue.progress().batch_size == 3

    queue.remove(second.id)
    assert queue.progress().batch_size == 2


def test_overall_progress_all_failed_is_zero(queue_factory, spec_factory):
    queue = queue_factory()
    queue.add_task(spec_factory(FAIL))
    assert wait_until(idle(queue))
    assert queue.progress().percent == 0.0


def test_remove_only_non_running(queue_factory, spec_factory, fake_downloader):
    queue = queue_factory()
    running, waiting = queue.add_tasks([spec_factory(BLOCK_1), spec_factory(URL_A)])
    assert wait_until(lambda: fake_downloader.running == 1)
    assert not queue.remove(running.id)
    assert queue.remove(waiting.id)
    fake_downloader.release(BLOCK_1)


def test_cancel_all_does_not_start_waiting_tasks(queue_factory, spec_factory, fake_downloader, monkeypatch):
    """取消執行中的任務後，排程器不得在「全部取消」處理完之前啟動等待中的任務。"""
    queue = queue_factory(max_concurrent=1)
    queue.add_tasks([spec_factory(BLOCK_1), spec_factory(URL_A), spec_factory(URL_B)])
    assert wait_until(lambda: fake_downloader.running == 1)
    real_cancel = queue.cancel

    def slow_cancel(task_id):
        result = real_cancel(task_id)
        time.sleep(0.05)  # 放大競爭視窗：讓執行中任務有時間結束並觸發排程
        return result

    monkeypatch.setattr(queue, "cancel", slow_cancel)
    assert queue.cancel_all() == 3
    assert wait_until(lambda: all(s is TaskStatus.CANCELLED for s in statuses(queue)))
    assert fake_downloader.started == [BLOCK_1]


def test_move_to_front_and_back_keeps_other_tasks_in_place(queue_factory, spec_factory, db):
    """優先下載：只在等待中的任務之間移動；已結束的任務位置不變，重新開啟程式後順序相同。"""
    q = queue_factory(paused=True)
    tasks = q.add_tasks([spec_factory(f"https://youtu.be/{c * 11}") for c in "abcdef"])
    ids = {c: t.id for c, t in zip("abcdef", tasks, strict=True)}
    names = {v: k for k, v in ids.items()}
    order = lambda: "".join(names[t.id] for t in q.tasks())  # noqa: E731
    q.cancel(ids["b"])
    assert q.move_to([ids["f"], ids["d"]], True) == 2
    assert order() == "dbface"  # b（已取消）留在第 2 個位置；d、f 維持彼此的順序
    assert q.move_to([ids["d"], ids["b"]], False) == 1  # 已取消的不能移動
    assert order() == "fbaced"
    assert "".join(names[t.id] for t in db.load_tasks()) == "fbaced"
    assert q.move_to([ids["b"], 9999], True) == 0
    assert q._next_waiting().id == ids["f"]


def test_move_to_front_with_repeated_sort_order(queue_factory, spec_factory, db):
    q = queue_factory(paused=True)
    tasks = q.add_tasks([spec_factory(f"https://youtu.be/{c * 11}") for c in "abc"])
    for task in q._tasks.values():
        task.sort_order = 1
    assert q.move_to([tasks[2].id], True) == 1
    assert [t.id for t in q.tasks()] == [tasks[2].id, tasks[0].id, tasks[1].id]
    added = q.add_tasks([spec_factory("https://youtu.be/ddddddddddd")])[0]
    assert q.tasks()[-1].id == added.id  # 之後加入的仍排在最後


def test_queue_is_not_idle_between_two_tasks(queue_factory, spec_factory, monkeypatch):
    """上一個任務已結束、下一個還沒開始的瞬間，不可當成全部完成（會太早通知或開啟資料夾）。"""
    queue = queue_factory(paused=True)
    seen = []
    schedule = queue._schedule

    def spy():
        seen.append((queue.has_active_tasks(), queue.pending_count(), queue.is_idle()))
        schedule()

    queue.add_tasks([spec_factory(URL_A), spec_factory(URL_B)])
    monkeypatch.setattr(queue, "_schedule", spy)
    queue.resume()
    assert wait_until(lambda: len(seen) == 3 and queue.is_idle())
    assert seen == [(False, 2, False), (False, 1, False), (False, 0, True)]  # 開始前、兩個任務之間、全部結束
