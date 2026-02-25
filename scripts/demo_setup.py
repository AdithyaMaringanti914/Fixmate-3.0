import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from db import init_db, log_fix_outcome  # noqa: E402


def main() -> None:
    init_db()

    history = [
        ('wifi not connecting', 'wifi / internet connection not working', 'netsh winsock reset', 'Reset Windows network stack', 'fixed'),
        ('wifi not connecting', 'wifi / internet connection not working', 'netsh winsock reset', 'Reset Windows network stack', 'fixed'),
        ('wifi not connecting', 'wifi / internet connection not working', 'netsh winsock reset', 'Reset Windows network stack', 'fixed'),
        ('internet slow', 'wifi / internet connection not working', 'ipconfig /release && ipconfig /renew', 'Renew IP address', 'fixed'),
        ('internet slow', 'wifi / internet connection not working', 'ipconfig /release && ipconfig /renew', 'Renew IP address', 'partial'),
        ('pc is slow', 'slow performance / lag', 'cleanmgr /sagerun:1', 'Free disk space automatically', 'fixed'),
        ('pc is slow', 'slow performance / lag', 'cleanmgr /sagerun:1', 'Free disk space automatically', 'fixed'),
        ('blue screen crash', 'blue screen (BSOD crash)', 'sfc /scannow', 'Repair system file corruption', 'fixed'),
        ('blue screen crash', 'blue screen (BSOD crash)', 'sfc /scannow', 'Repair system file corruption', 'partial'),
        ('no sound', 'audio not working', 'net stop Audiosrv && net start Audiosrv', 'Restart Windows Audio service', 'fixed'),
        ('no sound', 'audio not working', 'net stop Audiosrv && net start Audiosrv', 'Restart Windows Audio service', 'fixed'),
        ('printer not working', 'printer not printing', 'net stop spooler && net start spooler', 'Restart Print Spooler', 'fixed'),
    ]

    for user_problem, matched_problem, command, description, result in history:
        log_fix_outcome(
            user_problem=user_problem,
            matched_problem=matched_problem,
            solution_command=command,
            solution_description=description,
            result=result,
        )

    print(f'Added {len(history)} historical fix outcomes')
    print('Demo ready. Run: python app.py')
    print('Open: http://localhost:5050')


if __name__ == '__main__':
    main()
