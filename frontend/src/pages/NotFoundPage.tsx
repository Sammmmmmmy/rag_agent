import { Link } from 'react-router-dom';
import { usePageTitle } from '../lib/usePageTitle';

export function NotFoundPage() {
  usePageTitle('页面不存在');
  return (
    <div className="page">
      <div className="empty-state not-found">
        <h2>这张台面上没有这一页。</h2>
        <p>地址可能写错了，也可能这里没有放东西。</p>
        <Link className="text-link-button" to="/chat">
          回到问答
        </Link>
      </div>
    </div>
  );
}
