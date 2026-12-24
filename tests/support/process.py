"""Linux-only test child control with an explicit arrival handshake."""

import multiprocessing
import signal


def _worker(channel, operation):
    def stop(point):
        channel.send(point)
        channel.recv()  # Only the parent may terminate this child.

    operation(stop)


def kill_at(case, point, operation):
    context = multiprocessing.get_context("fork")
    parent, child = context.Pipe()
    with parent, child:
        process = context.Process(target=_worker, args=(child, operation))
        process.start()
        child.close()
        try:
            case.assertTrue(parent.poll(30), f"{point} timeout")
            case.assertEqual(parent.recv(), point)
        finally:
            if process.is_alive():
                process.kill()
            process.join(30)
        case.assertEqual(process.exitcode, -signal.SIGKILL)
        process.close()
