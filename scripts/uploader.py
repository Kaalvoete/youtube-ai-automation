#!/usr/bin/env python3
"""
YouTube Uploader - Automatically uploads videos to YouTube
"""

import os
import json
from pathlib import Path
from typing import Dict, Optional
from dotenv import load_dotenv

load_dotenv()

class YouTubeUploader:
    """
    Handles video uploads to YouTube with metadata
    """
    
    SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

    def __init__(self, credentials_file: str = "youtube_credentials.json",
                 token_file: str = "youtube_token.json"):
        self.channel_id = os.getenv("YOUTUBE_CHANNEL_ID")
        self.credentials_file = credentials_file
        self.token_file = token_file
        self.setup_client()

    def _load_credentials(self):
        """Load saved OAuth credentials, refreshing or signing in as needed."""
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds = None
        if os.path.exists(self.token_file):
            creds = Credentials.from_authorized_user_file(self.token_file, self.SCOPES)

        if creds and creds.valid:
            return creds

        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not os.path.exists(self.credentials_file):
                raise FileNotFoundError(
                    f"{self.credentials_file} not found. Create an OAuth 2.0 Desktop "
                    "client in Google Cloud Console and save its JSON here "
                    "(see `python main.py setup`)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(self.credentials_file, self.SCOPES)
            # Opens a browser once; the token is saved so later runs are unattended.
            creds = flow.run_local_server(port=0)

        with open(self.token_file, "w") as f:
            f.write(creds.to_json())
        return creds

    def setup_client(self):
        """Initialize an authenticated YouTube API client"""
        self.youtube = None
        try:
            from googleapiclient.discovery import build
            from googleapiclient.http import MediaFileUpload
        except ImportError:
            print("Install: pip install google-api-python-client google-auth-oauthlib")
            return

        self.MediaFileUpload = MediaFileUpload
        try:
            creds = self._load_credentials()
            self.youtube = build("youtube", "v3", credentials=creds)
        except Exception as e:
            print(f"YouTube authentication failed: {e}")

    def upload_video(self, video_file: str, metadata: Dict,
                     visibility: str = "public", made_for_kids: bool = False,
                     thumbnail: Optional[str] = None) -> Optional[str]:
        """
        Upload a video to YouTube
        """
        
        if not os.path.exists(video_file) or os.path.getsize(video_file) == 0:
            print(f"Video file missing or empty, not uploading: {video_file}")
            return None
        
        if not self.youtube:
            print("YouTube client not initialized")
            return None
        
        try:
            body = {
                "snippet": {
                    "title": metadata.get("title", "New Video"),
                    "description": metadata.get("description", ""),
                    "tags": metadata.get("tags", []),
                    "categoryId": metadata.get("category_id", "28")
                },
                "status": {
                    "privacyStatus": visibility,
                    "madeForKids": made_for_kids
                }
            }
            
            media = self.MediaFileUpload(
                video_file,
                chunksize=-1,
                resumable=True,
                mimetype='video/mp4'
            )
            
            request = self.youtube.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media
            )
            
            response = request.execute()
            video_id = response['id']
            
            print(f"✅ Video uploaded successfully!")
            print(f"Video ID: {video_id}")
            print(f"URL: https://www.youtube.com/watch?v={video_id}")

            if thumbnail and os.path.exists(thumbnail):
                self.set_thumbnail(video_id, thumbnail)

            return video_id
        
        except Exception as e:
            print(f"Error uploading video: {e}")
            return None
    
    def set_thumbnail(self, video_id: str, thumbnail: str):
        """Attach a custom thumbnail. Needs a phone-verified YouTube channel."""
        try:
            self.youtube.thumbnails().set(
                videoId=video_id,
                media_body=self.MediaFileUpload(thumbnail, mimetype="image/jpeg"),
            ).execute()
            print("✅ Thumbnail set")
        except Exception as e:
            print(f"Thumbnail not set (verify your channel at youtube.com/verify to allow custom thumbnails): {e}")

    def schedule_upload(self, video_file: str, metadata: Dict, 
                       publish_time: str) -> Optional[str]:
        """
        Schedule a video for upload at a specific time
        """
        
        if not self.youtube:
            return None
        
        try:
            body = {
                "snippet": {
                    "title": metadata.get("title", "New Video"),
                    "description": metadata.get("description", ""),
                    "tags": metadata.get("tags", []),
                    "categoryId": "28"
                },
                "status": {
                    "privacyStatus": "private",
                    "publishAt": publish_time
                }
            }
            
            media = self.MediaFileUpload(
                video_file,
                chunksize=-1,
                resumable=True,
                mimetype='video/mp4'
            )
            
            request = self.youtube.videos().insert(
                part="snippet,status",
                body=body,
                media_body=media
            )
            
            response = request.execute()
            video_id = response['id']
            
            print(f"✅ Video scheduled for: {publish_time}")
            print(f"Video ID: {video_id}")
            
            return video_id
        
        except Exception as e:
            print(f"Error scheduling video: {e}")
            return None
