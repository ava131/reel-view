import uvicorn
from backend.app.config import PORT

if __name__ == '__main__':
    uvicorn.run('backend.app.main:app', host='127.0.0.1', port=PORT, access_log=False)
