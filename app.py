from flask import Flask, request, jsonify, render_template, current_app
from config import Config
from models import db, User, Message
from core import executor, process_message_task
from sqlalchemy import desc

app = Flask(__name__)
app.config.from_object(Config)

# Initialize Plugins
db.init_app(app)

# Create Database tables right away for simplification (SQLite native)
with app.app_context():
    db.create_all()

@app.route('/', methods=['GET'])
def index():
    return render_template('dashboard.html')

@app.route('/api/stats', methods=['GET'])
def get_stats():
    """Simple API for dashboard JS fetching"""
    users_count = User.query.count()
    msgs_count = Message.query.count()
    
    # Grab last 5 messages for display
    recent_msgs = Message.query.order_by(desc(Message.timestamp)).limit(5).all()
    recent_list = []
    for rm in recent_msgs:
        recent_list.append({
            "role": rm.role,
            "content": rm.content,
            "time": rm.timestamp.strftime("%H:%M:%S - %d/%m/%Y")
        })
        
    return jsonify({
        "status": "success",
        "total_users": users_count,
        "total_messages": msgs_count,
        "recent_activity": recent_list
    })

@app.route('/webhook', methods=['GET'])
def verify_webhook():
    """
    Meta Webhook Verification Endpoint.
    Meta fires a GET request here periodically to verify app config.
    """
    mode = request.args.get('hub.mode')
    token = request.args.get('hub.verify_token')
    challenge = request.args.get('hub.challenge')

    if mode and token:
        if mode == 'subscribe' and token == Config.META_VERIFY_TOKEN:
            app.logger.info("Webhook Verified Properly!")
            return challenge, 200
        else:
            return "Forbidden", 403
    return "Not meant to be viewed directly.", 400

@app.route('/webhook', methods=['POST'])
def handle_webhook():
    """
    Receives incoming WhatsApp msgs from Meta.
    Returns 200 immediately and processes logic on background ThreadPool.
    """
    data = request.get_json()
    
    # Basic Validation
    if data.get('object'):
        if data.get('entry') and data['entry'][0].get('changes') and data['entry'][0]['changes'][0].get('value'):
            value = data['entry'][0]['changes'][0]['value']
            
            # Check if there is a 'messages' array inside value
            if 'messages' in value:
                message = value['messages'][0]
                user_phone = message.get('from') # The sender's phone number
                
                # Handling pure text for Phase 1
                if message.get('type') == 'text':
                    body = message['text']['body']
                    wa_id = message.get('id')
                    
                    app.logger.info(f"Incoming Text from {user_phone}: {body}")
                    
                    # NOTE: Quick DB saving logic here
                    # user = User.query.filter_by(phone_number=user_phone).first()
                    # if not user:
                    #     user = User(phone_number=user_phone)
                    #     db.session.add(user)
                    #     db.session.commit()
                        
                    # Queue task to Ollama and WhatsApp out immediately
                    executor.submit(
                        process_message_task, 
                        app.app_context, 
                        body, 
                        user_phone
                    )
                    
        return "EVENT_RECEIVED", 200
    else:
        return jsonify({"status": "not expected format"}), 404

if __name__ == '__main__':
    # Run the native flask server locally
    app.run(debug=True, host='0.0.0.0', port=5000)
